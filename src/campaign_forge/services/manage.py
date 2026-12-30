"""Keeping order among campaigns: copy, archive, delete, and what needs a person (ADR-054)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from ..domain.campaign import Campaign, CampaignStatus
from ..domain.listing import Position
from ..domain.scope import Scope
from ..exceptions import ConflictError
from ..models import MAX_NAME_LEN
from ..orchestration.state import RunStatus
from ..storage import CampaignExtent, CampaignRow, CampaignStore
from .brands import brand_digests
from .campaigns import INTERRUPTED, CampaignService, RunState
from .runs import RunService

#: Why a campaign waits for a person, the most urgent first.
AttentionReason = Literal["approval", "paused", "failed", "interrupted", "outdated"]
_BY_STATUS: dict[str, AttentionReason] = {
    RunStatus.WAITING_FOR_APPROVAL.value: "approval",
    RunStatus.PAUSED.value: "paused",
    RunStatus.FAILED.value: "failed",
    INTERRUPTED: "interrupted",
}
_URGENCY = {reason: place for place, reason in enumerate((*_BY_STATUS.values(), "outdated"))}
_PAGE = 100


@dataclass(frozen=True)
class Attention:
    """A campaign that waits for a person, and why. One reason: the most urgent."""

    campaign: Campaign
    reason: AttentionReason
    #: What the run says about it, for example the limit that paused it.
    detail: str | None
    #: How many texts were written with older settings.
    outdated: int
    since: datetime


class CampaignManager:
    def __init__(self, store: CampaignStore, campaigns: CampaignService, runs: RunService) -> None:
        self._store = store
        self._campaigns = campaigns
        self._runs = runs

    def duplicate(
        self, scope: Scope, campaign_id: str, *, name: str | None = None, texts: bool = False
    ) -> Campaign:
        """A new draft with the same settings, facts and sources and, if asked for, the newest
        texts."""
        name = name or _copy_name(self._store.get(scope, campaign_id).name)
        if not texts:
            return self._store.duplicate(scope, campaign_id, name=name)
        view = self._campaigns.view(scope, campaign_id)
        # The copy knows no earlier brief, so it cannot see by field what a text depends on.
        current = self._campaigns.settings(scope, view.campaign)
        right_for = {
            text.item.id: text.version.brief_digest if text.outdated else current
            for text in view.content
        }
        return self._store.duplicate(scope, campaign_id, name=name, texts=right_for)

    def set_archived(self, scope: Scope, campaign_id: str, archived: bool) -> None:
        self._store.set_archived(scope, campaign_id, archived)

    def extent(self, scope: Scope, campaign_id: str) -> CampaignExtent:
        """What :meth:`delete` would remove, for the question before it."""
        self._campaigns.state(scope, campaign_id)
        return self._store.extent(scope, campaign_id)

    def delete(self, scope: Scope, campaign_id: str) -> None:
        """Delete a campaign with its texts, their versions, and the records of its runs.

        The runs go first. If the process dies in between, the campaign is still there and
        can be deleted again, while the other way round the records would stay unnoticed.

        Raises:
            ConflictError: while one of its runs is executing. Nothing is deleted then.
        """
        runs = self._store.runs_of(scope, campaign_id)
        if not all(self._runs.is_still(run_id, scope=scope) for run_id in runs):
            raise ConflictError(
                "A run is active for this campaign. Cancel it, or wait until it is over, "
                "before you delete the campaign."
            )
        for run_id in runs:
            self._runs.delete(run_id, scope=scope)
        self._store.delete(scope, campaign_id, runs=runs)

    def attention(self, scope: Scope) -> list[Attention]:
        """The campaigns that wait for a person, the most urgent first. Not archived ones."""
        found = []
        brands = brand_digests(self._runs.memory, scope)
        # All rows first: to look at a run can change its campaign, and so its place.
        for row in {row.campaign.id: row for row in self._rows(scope)}.values():
            state = None
            if row.run is not None and not row.run.settled:
                state = self._campaigns.state(scope, row.campaign.id)
            status = state.status if state else row.run.status if row.run else None
            outdated = self._campaigns.outdated(row, brands)
            reason = _BY_STATUS.get(status or "") or ("outdated" if outdated else None)
            if reason is not None and not _is_settled(row.campaign, reason):
                detail = _detail(state) if reason in ("paused", "failed") else None
                since = row.campaign.updated_at
                found.append(Attention(row.campaign, reason, detail, outdated, since))
        return sorted(found, key=lambda entry: _URGENCY[entry.reason])  # keeps the newest first

    def _rows(self, scope: Scope) -> Iterator[CampaignRow]:
        after: Position | None = None
        while True:
            page = self._store.page(scope, limit=_PAGE, after=after)
            yield from page.rows
            after = page.next
            if after is None:
                return


def _is_settled(campaign: Campaign, reason: AttentionReason) -> bool:
    """Whether a person has decided about it. Going live is a decision about the texts as they
    are. A run that waits was started for something else, and still needs a look."""
    live = campaign.status in (CampaignStatus.ACTIVE, CampaignStatus.COMPLETED)
    return live and reason in ("failed", "outdated")


def _detail(state: RunState | None) -> str | None:
    if state is None:
        return None
    return state.error or (state.record.status_reason if state.record else None)


def _copy_name(name: str) -> str:
    suffix = " (copy)"
    return name[: MAX_NAME_LEN - len(suffix)] + suffix
