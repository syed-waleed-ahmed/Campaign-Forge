"""Approving texts, and taking a campaign live and back (ADR-049).

A status says what a person decided. It locks nothing: a text of an active campaign can still
be edited, and then it is not approved any more.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..agents.claims import in_english
from ..agents.fields import content_text
from ..domain.activity import Activity, ActivityEntry, ActivityKind
from ..domain.campaign import Campaign, CampaignStatus
from ..domain.scope import Scope
from ..evaluation.launch import LaunchCheck, LaunchText, RuleId, check_brand, check_launch
from ..exceptions import ConflictError, InvalidEditError
from ..storage import CampaignStore
from .campaigns import CampaignService, CampaignView, Content
from .limits import shown_lengths
from .reviews import ReviewService, published

__all__ = ["LaunchService", "LaunchView", "RuleId"]

#: What a person can change a status to. A draft becomes planned with its first approved plan.
_NEXT: dict[CampaignStatus, tuple[CampaignStatus, ...]] = {
    CampaignStatus.DRAFT: (),
    CampaignStatus.PLANNED: (CampaignStatus.ACTIVE,),
    CampaignStatus.ACTIVE: (CampaignStatus.COMPLETED, CampaignStatus.PLANNED),
    CampaignStatus.COMPLETED: (CampaignStatus.ACTIVE,),
}
_NO_TEXTS = "This campaign has no texts yet."
_STILL_WRITING = "A run is still writing texts. Wait until it is over, or cancel it."


@dataclass(frozen=True)
class LaunchView:
    campaign: Campaign
    #: ``None``: there is no text to check yet.
    check: LaunchCheck | None
    #: The statuses that a person can choose now.
    next: tuple[CampaignStatus, ...]
    #: Why the campaign cannot go live now.
    blocked: str | None
    #: The last change of the status, with its reason.
    last_change: Activity | None


class LaunchService:
    def __init__(
        self,
        campaigns: CampaignService,
        store: CampaignStore,
        reviews: ReviewService,
        *,
        on_approval: Callable[[Scope, str, str, int], None],
    ) -> None:
        self._campaigns = campaigns
        self._store = store
        self._reviews = reviews
        self._on_approval = on_approval

    # ------------------------------------------------------------------ #
    # Approvals
    # ------------------------------------------------------------------ #
    def approve(self, scope: Scope, campaign_id: str, item_id: str, *, version: int) -> Content:
        """Approve the newest version of a text for the brief and the brand as they are now.

        Raises:
            ConflictError: if there is a newer version, or nobody publishes this text.
        """
        campaign = self._store.get(scope, campaign_id)
        settings = self._campaigns.settings(scope, campaign)
        text = self._campaigns.content(scope, campaign_id, item_id)
        if not published(text.item):
            raise ConflictError(f"{text.title}: this is not published, so it needs no approval.")
        self._reviews.reviews.approve(
            scope, campaign_id, item_id, version=version, brief=campaign.brief, settings=settings
        )
        self._on_approval(scope, campaign_id, item_id, version)
        return self._campaigns.content(scope, campaign_id, item_id)

    def withdraw(self, scope: Scope, campaign_id: str, item_id: str, *, version: int) -> Content:
        self._reviews.reviews.withdraw(scope, campaign_id, item_id, version=version)
        return self._campaigns.content(scope, campaign_id, item_id)

    # ------------------------------------------------------------------ #
    # Going live
    # ------------------------------------------------------------------ #
    def view(self, scope: Scope, campaign_id: str) -> LaunchView:
        """The launch check as of now. Calls no model."""
        view = self._campaigns.view(scope, campaign_id)
        check = _check(view)
        blocked = None
        if check is None:
            blocked = _NO_TEXTS
        elif view.run is not None and view.run.running:
            blocked = _STILL_WRITING
        return LaunchView(
            view.campaign,
            check,
            _NEXT[view.campaign.status],
            blocked,
            self._reviews.last_change(scope, campaign_id),
        )

    def change(
        self,
        scope: Scope,
        campaign_id: str,
        status: CampaignStatus,
        *,
        revision: int,
        seen: str | None = None,
        reason: str = "",
    ) -> LaunchView:
        """Change the status.

        Args:
            seen: The digest of the launch check that the person has read. Needed to go live.
            reason: Why, which the log keeps. Needed to go live with open points.

        Raises:
            ConflictError: if the campaign or the check changed, or this step is not possible.
            InvalidEditError: if a reason is missing.
        """
        view = self.view(scope, campaign_id)
        if status not in view.next:
            raise ConflictError(
                f"A campaign that is {view.campaign.status.value} cannot become {status.value}."
            )
        open_points = None
        if status is CampaignStatus.ACTIVE:
            if view.blocked is not None or view.check is None:
                raise ConflictError(view.blocked or _NO_TEXTS)
            if seen != view.check.digest():
                raise ConflictError("The launch check changed after you opened it. Read it again.")
            open_points = view.check.open_points
            if open_points and not reason.strip():
                raise InvalidEditError(["reason: Say why you go live with open points."])
        entry = ActivityEntry(
            kind=ActivityKind.STATUS_CHANGED, note=reason.strip(), open_points=open_points
        )
        self._store.set_status(scope, campaign_id, status, revision=revision, entry=entry)
        return self.view(scope, campaign_id)


def _check(view: CampaignView) -> LaunchCheck | None:
    texts = [content for content in view.content if published(content.item)]
    if not texts:
        return None
    checked = [
        LaunchText(
            id=text.item.id,
            title=text.title,
            kind=text.item.kind,
            data=text.version.artifact.data,
            approved=text.approval is not None,
            outdated_by=text.outdated_by,
            english=in_english(
                content_text(text.version.artifact.data), text.version.artifact.language
            ),
            accepted=frozenset(note.key for note in text.review.accepted_in(text.item)),
            shown=shown_lengths(text.item.kind, text.version.artifact.data),
        )
        for text in texts
    ]
    launch = check_launch(checked, view.review.sheet, view.campaign.dates)
    if view.campaign.brand_id is None:
        return launch
    profile = view.brand.profile if view.brand else None
    return LaunchCheck((*launch.rules, check_brand(checked, profile)))
