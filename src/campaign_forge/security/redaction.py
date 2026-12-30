"""Secret redaction for log records and user-facing error messages.

Two complementary mechanisms:

* **Known secret values** (the API keys actually configured) are replaced
  verbatim. This covers keys without a recognisable prefix.
* **Key-shaped patterns** for common providers are replaced even when the value
  is not configured locally, e.g. a key echoed back inside a provider's error
  message.

A traceback that holds a secret is logged as redacted text. The package never logs
locals in tracebacks, and keys are held in ``SecretStr`` fields so they do not appear
in object reprs.
"""

from __future__ import annotations

import logging
import re
import threading
import traceback
from collections.abc import Iterable

REDACTED = "[REDACTED]"
_MIN_SECRET_LEN = 8

_KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bgsk_[A-Za-z0-9]{16,}"),  # Groq
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),  # Google
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),  # OpenAI-style
    re.compile(r"\btvly-[A-Za-z0-9_\-]{16,}"),  # Tavily
    re.compile(r"\bxkeysib-[A-Za-z0-9\-]{16,}"),  # Brevo
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}"),  # Authorization headers
)


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Return ``text`` with known secrets and key-shaped strings replaced."""
    result = text
    for secret in sorted({s for s in secrets if len(s) >= _MIN_SECRET_LEN}, key=len, reverse=True):
        result = result.replace(secret, REDACTED)
    for pattern in _KEY_PATTERNS:
        result = pattern.sub(REDACTED, result)
    return result


class RedactingFilter(logging.Filter):
    """A logging filter that redacts secrets from each record's message and traceback."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._secrets: frozenset[str] = frozenset()
        self.add_secrets(secrets)

    def add_secrets(self, secrets: Iterable[str]) -> None:
        """Register additional secret values to redact."""
        new = {s for s in secrets if s and len(s) >= _MIN_SECRET_LEN}
        with self._lock:
            self._secrets = self._secrets | new

    def redact(self, text: str) -> str:
        """``text`` without the registered secrets and without key-shaped strings."""
        return redact(text, self._secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self.redact(message)
        if record.exc_info and record.exc_info[0] is not None:
            trace = "".join(traceback.format_exception(*record.exc_info)).rstrip()
            if self.redact(trace) != trace:  # a handler would render the original
                redacted = f"{redacted}\n{self.redact(trace)}"
                record.exc_info = record.exc_text = None
        if redacted != message:
            record.msg = redacted
            record.args = None
        return True
