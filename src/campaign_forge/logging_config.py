"""Centralised logging configuration.

Uses :class:`rich.logging.RichHandler` for readable, colourised console output, or one JSON
object per line for a log collector (``CF_LOG_FORMAT=json``, ADR-063).
Library code obtains loggers via :func:`get_logger` and never configures
handlers itself, so importing the package stays quiet until an application
(the CLI, the API server) explicitly opts in with :func:`configure_logging`.

Known secrets and key-shaped strings are redacted in both formats, also in tracebacks.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sys
from collections.abc import Iterable, Iterator, Mapping
from contextvars import ContextVar
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Literal

from rich.console import Console
from rich.logging import RichHandler

from .security.redaction import RedactingFilter

LogFormat = Literal["text", "json"]

_LOGGER_NAMESPACE = "campaign_forge"
_redactor = RedactingFilter()
_handlers: dict[LogFormat, logging.Handler] = {}
_context: ContextVar[Mapping[str, str]] = ContextVar(
    "campaign_forge_log_context", default=MappingProxyType({})
)


def add_log_context(**fields: str) -> None:
    """Add fields to every later log line of this thread or task."""
    _context.set({**_context.get(), **fields})


@contextlib.contextmanager
def log_context(**fields: str) -> Iterator[None]:
    """Add fields to every log line that is written inside the block."""
    token = _context.set({**_context.get(), **fields})
    try:
        yield
    finally:
        _context.reset(token)


def current_log_context() -> Mapping[str, str]:
    """What this thread or task is working on, e.g. ``request_id`` or ``run_id``."""
    return _context.get()


class _TextFormatter(logging.Formatter):
    """The message, and the request it belongs to."""

    def formatMessage(self, record: logging.LogRecord) -> str:
        message = super().formatMessage(record)
        request_id = _context.get().get("request_id")
        if not request_id:
            return message
        first, line_break, rest = message.partition("\n")
        return f"{first} [request {request_id}]{line_break}{rest}"


class _JsonFormatter(logging.Formatter):
    """One JSON object per line. ``extra={"fields": {...}}`` of a log call adds fields.

    Every value is redacted before it is encoded: after that a secret with a quote or a
    backslash in it would look different.
    """

    def format(self, record: logging.LogRecord) -> str:
        created = datetime.fromtimestamp(record.created, timezone.utc)
        entry: dict[str, object] = {
            "timestamp": created.isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **_context.get(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception.type"] = record.exc_info[0].__name__
            entry["exception.stacktrace"] = self.formatException(record.exc_info)
        return json.dumps({key: _plain(value) for key, value in entry.items()})


def _plain(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _redactor.redact(str(value))


class _JsonHandler(logging.Handler):
    """Writes each line to the standard error of the moment, as rich does."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            print(self.format(record), file=sys.stderr, flush=True)
        except Exception:  # a log line never breaks the work it reports
            self.handleError(record)


def _handler(log_format: LogFormat) -> logging.Handler:
    """The handler for a format. Logs go to stderr: stdout stays reserved for data."""
    if log_format not in _handlers:
        handler: logging.Handler
        if log_format == "json":
            handler = _JsonHandler()
            handler.setFormatter(_JsonFormatter())
        else:
            handler = RichHandler(
                console=Console(stderr=True),
                rich_tracebacks=True,
                show_path=False,
                markup=False,
                omit_repeated_times=False,
            )
            handler.setFormatter(_TextFormatter("%(message)s", datefmt="[%X]"))
            handler.addFilter(_redactor)
        _handlers[log_format] = handler
    return _handlers[log_format]


def configure_logging(
    level: str = "INFO", *, secrets: Iterable[str] = (), log_format: LogFormat = "text"
) -> None:
    """Configure the package logger with a console handler and secret redaction.

    Idempotent: calling it again updates the level and the format, and adds any new secrets
    to redact. Only the ``campaign_forge`` logger is touched, so we never hijack the
    root logger of a host application that imports this package as a library.

    Args:
        level: Log level name.
        secrets: Secret values (e.g. ``Settings.secret_values()``) to redact
            verbatim. Key-shaped strings are redacted regardless.
        log_format: ``text`` for a person, ``json`` for a log collector.
    """
    logger = logging.getLogger(_LOGGER_NAMESPACE)
    logger.setLevel(level.upper())
    logger.propagate = False
    _redactor.add_secrets(secrets)
    handler = _handler(log_format)
    if handler not in logger.handlers:
        for other in _handlers.values():
            logger.removeHandler(other)
        logger.addHandler(handler)


def include_server_logs(name: str, log_format: LogFormat) -> None:
    """Give the logger of a web server the redaction and the format of this package."""
    logger = logging.getLogger(name)
    if log_format == "json":
        logger.handlers = [_handler("json")]
        logger.propagate = False
    else:
        logger.addFilter(_redactor)  # a second time changes nothing


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the ``campaign_forge`` namespace."""
    return logging.getLogger(f"{_LOGGER_NAMESPACE}.{name}")
