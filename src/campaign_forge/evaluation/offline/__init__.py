"""A deterministic, offline responder that produces valid output for every built-in agent.

It powers the offline eval (a key-free CI gate), the integration tests and the offline demo
(``CF_PROVIDER=fake``), with which the public preview is recorded.
It routes on the ``agent`` metadata of each request, and grounds its output in the product
name and channels it reads back from the framed brief, so the deterministic checks and the
contract validators exercise real data.

Its output is synthetic and must be labeled as simulated wherever it is shown.
"""

from __future__ import annotations

from ...exceptions import ConfigurationError
from ...providers.base import CompletionRequest
from . import analytics, assistant, content, legacy, quality, refine, research, seo, strategy
from .pages import OfflinePages
from .request import Responder
from .search import OFFLINE_COMPETITOR, OFFLINE_SEARCH_SPEC, OfflineSearch

RESPONDERS: dict[str, Responder] = {
    **research.RESPONDERS,
    **strategy.RESPONDERS,
    **content.RESPONDERS,
    **seo.RESPONDERS,
    **analytics.RESPONDERS,
    **quality.RESPONDERS,
    **refine.RESPONDERS,
    **assistant.RESPONDERS,
    **legacy.RESPONDERS,
}


def offline_responder(request: CompletionRequest) -> str:
    """Deterministic output for the requesting agent (``request.metadata['agent']``)."""
    agent = request.metadata.get("agent", "")
    responder = RESPONDERS.get(agent)
    if responder is None:
        raise ConfigurationError(f"The offline responder has no script for agent {agent!r}.")
    return refine.changed(request) if refine.is_change(request) else responder(request)


__all__ = [
    "OFFLINE_COMPETITOR",
    "OFFLINE_SEARCH_SPEC",
    "RESPONDERS",
    "OfflinePages",
    "OfflineSearch",
    "offline_responder",
]
