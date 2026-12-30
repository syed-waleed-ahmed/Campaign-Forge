"""The sources of a campaign, and how much of each one its research reads (ADR-071).

A request to a model on a free tier has room for a few thousand characters, so all sources of a
campaign share one limit. What a step reads of a source is said here before anything runs, by
the same rule that the step follows.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ..core.agent import InputSpec
from ..core.registry import AgentRegistry
from ..domain.campaign import Campaign
from ..domain.campaign_sources import CampaignSource, SourceDraft, in_order
from ..domain.scope import Scope
from ..domain.sources import SOURCES_INPUT, shares
from ..orchestration.templates import get_template
from ..storage import CampaignStore, SourceStore
from .links import landing_address


@dataclass(frozen=True)
class SourceLine:
    source: CampaignSource
    #: How many characters of the text a step reads. The rest is cut.
    read: int


@dataclass(frozen=True)
class SourcesView:
    campaign: Campaign
    lines: tuple[SourceLine, ...]
    #: The names of the steps that read the sources.
    readers: tuple[str, ...]
    #: How many characters of all sources together each of them reads.
    limit: int


class SourceService:
    def __init__(
        self, store: SourceStore, campaigns: CampaignStore, registry: AgentRegistry
    ) -> None:
        self._store = store
        self._campaigns = campaigns
        self._registry = registry

    def view(self, scope: Scope, campaign_id: str) -> SourcesView:
        sources = self._store.all(scope, campaign_id)
        # After the sources, so the revision is never older than what is shown with it.
        campaign = self._campaigns.get(scope, campaign_id)
        readers = dict(self._readers(campaign.workflow))
        limit = min((item.max_chars or 0 for item in readers.values()), default=0)
        # In the order of a run: which of two sources of one length gets more depends on it.
        ordered = in_order(sources)
        counted = shares([len(source.text) for source in ordered], limit)
        read = {s.id: chars for s, chars in zip(ordered, counted, strict=True)}
        lines = tuple(SourceLine(source, read[source.id]) for source in sources)
        return SourcesView(campaign, lines, tuple(readers), limit)

    def add(self, scope: Scope, campaign_id: str, draft: SourceDraft) -> None:
        """
        Raises:
            InvalidAddressError: if the draft has an address that is none.
            CapacityError: if the campaign has as many sources as it can have.
        """
        self._store.add(scope, campaign_id, _checked(draft))

    def update(
        self, scope: Scope, campaign_id: str, source_id: str, draft: SourceDraft, *, revision: int
    ) -> None:
        """
        Raises:
            InvalidAddressError: if the draft has an address that is none.
            ConflictError: if the source changed since ``revision``.
        """
        self._store.update(scope, campaign_id, source_id, _checked(draft), revision=revision)

    def remove(self, scope: Scope, campaign_id: str, source_id: str, *, revision: int) -> None:
        """
        Raises:
            ConflictError: if the source changed since ``revision``.
        """
        self._store.remove(scope, campaign_id, source_id, revision=revision)

    def _readers(self, workflow: str) -> Iterator[tuple[str, InputSpec]]:
        """The steps of a campaign type that read the sources, each with what it declares."""
        for step in get_template(workflow).steps:
            spec = self._registry.spec(step.agent)
            for item in spec.inputs:
                if step.inputs.get(item.name) == f"input:{SOURCES_INPUT}":
                    yield spec.name, item


def _checked(draft: SourceDraft) -> SourceDraft:
    if not draft.url.strip():
        return draft.model_copy(update={"url": ""})
    return draft.model_copy(update={"url": landing_address(draft.url)})
