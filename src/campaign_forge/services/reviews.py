"""Fact sheets, approvals and marked notes: what a person says about the texts of a campaign
(ADR-048, ADR-049)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ..agents.schemas import CONTENT_KINDS
from ..domain.activity import AcceptedNote, Activity, ActivityKind, Approval
from ..domain.campaign import Campaign, ContentItem, ContentVersion
from ..domain.scope import Scope
from ..evaluation.facts import FactSheet
from ..storage import ActivityStore, Database, FactStore, ReviewStore


@dataclass(frozen=True)
class Review:
    """All of it for one campaign, as it is now."""

    sheet: FactSheet = field(default_factory=FactSheet)
    approvals: Mapping[tuple[str, int], Approval] = field(default_factory=dict)
    accepted: tuple[AcceptedNote, ...] = ()
    #: The brief that a text has to be right for.
    brief_digest: str = ""

    def approval(self, version: ContentVersion) -> Approval | None:
        return self.approvals.get((version.item_id, version.number))

    def outdated(self, version: ContentVersion) -> bool:
        """Whether the brief changed since the text was written, and since it was approved."""
        approval = self.approval(version)
        digests = {version.brief_digest, approval.brief_digest if approval else None}
        return self.brief_digest not in digests

    def accepted_in(self, item: ContentItem) -> tuple[AcceptedNote, ...]:
        """What is marked as right in one text, or in all of them."""
        return tuple(note for note in self.accepted if note.item_id in (item.id, None))


class ReviewService:
    """Reads and writes what belongs to the texts of a campaign and is no text itself."""

    def __init__(self, database: Database) -> None:
        self.facts = FactStore(database)
        self.reviews = ReviewStore(database)
        self._activity = ActivityStore(database)

    def of(self, scope: Scope, campaign: Campaign) -> Review:
        """What is known about the texts of ``campaign``."""
        return Review(
            FactSheet(self.facts.all(scope, campaign.id), campaign.brief, campaign.dates),
            self.reviews.approvals(scope, campaign.id),
            tuple(self.reviews.accepted(scope, campaign.id)),
            campaign.brief.digest(),
        )

    def activity(
        self, scope: Scope, campaign_id: str, *, limit: int, before: int | None = None
    ) -> tuple[list[Activity], int | None]:
        """What happened to a campaign, newest first, and where the next page starts."""
        return self._activity.page(scope, campaign_id, limit=limit, before=before)

    def last_change(self, scope: Scope, campaign_id: str) -> Activity | None:
        """The last change of the campaign's status."""
        return self._activity.last(scope, campaign_id, ActivityKind.STATUS_CHANGED)


def published(item: ContentItem) -> bool:
    """Whether people outside read this. The plan and the visual concepts are for the team."""
    return item.kind in CONTENT_KINDS
