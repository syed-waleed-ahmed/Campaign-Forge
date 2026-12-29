"""Run events as log lines, for whoever runs the server (ADR-063).

The events are those the run record keeps anyway: no prompt and no answer is in them. A
model call gets the names of the OpenTelemetry GenAI conventions where one fits
(https://github.com/open-telemetry/semantic-conventions-genai). They are still in
development, so only these names are used and nothing is exported.
"""

from __future__ import annotations

import logging

from ..core.events import Event, EventType, Subscriber
from ..logging_config import get_logger, log_context

#: The names of the conventions for providers that we call something else.
_PROVIDER_NAMES = {"gemini": "gcp.gemini", "mistral": "mistral_ai"}

_PROBLEMS = {EventType.WARNING, EventType.PROVIDER_FALLBACK}

_log = get_logger("run")


def model_call_fields(event: Event) -> dict[str, object]:
    """What is known about one model call. A value that the provider did not give is left out."""
    data = event.data
    provider = str(data.get("provider", ""))
    fields = {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": _PROVIDER_NAMES.get(provider, provider) or None,
        "gen_ai.response.model": data.get("model"),
        "gen_ai.agent.id": data.get("agent"),
        "gen_ai.usage.input_tokens": data.get("prompt_tokens"),
        "gen_ai.usage.output_tokens": data.get("completion_tokens"),
        "duration_s": data.get("latency_s"),
        "retries": data["attempts"] - 1 if "attempts" in data else None,
    }
    if not data.get("usage_complete", True):  # zeros that would read like a measurement
        fields["gen_ai.usage.input_tokens"] = fields["gen_ai.usage.output_tokens"] = None
    return {name: value for name, value in fields.items() if value is not None}


def run_logger(level: int) -> Subscriber:
    """A subscriber of the engine's events that logs each one at ``level``."""

    def write(event: Event) -> None:
        if not _log.isEnabledFor(level):
            return
        fields: dict[str, object] = {"event": event.type.value}
        message = event.message
        if event.type is EventType.LLM_CALL_FINISHED:
            call = model_call_fields(event)
            fields.update(call)
            message = f"{message} in {call.get('duration_s', '?')} s"
        elif event.data.get("status"):
            fields["status"] = event.data["status"]
        problem = event.type in _PROBLEMS or event.data.get("status") == "failed"
        ids = {"run_id": event.run_id, **({"step_id": event.step_id} if event.step_id else {})}
        with log_context(**ids):
            _log.log(
                max(level, logging.WARNING) if problem and level >= logging.INFO else level,
                "%s: %s",
                event.run_id,
                message,
                extra={"fields": fields},
            )

    return write


def level_for(log_format: str) -> int:
    """A log for a machine gets every event. A person who reads it did not ask for them."""
    return logging.INFO if log_format == "json" else logging.DEBUG
