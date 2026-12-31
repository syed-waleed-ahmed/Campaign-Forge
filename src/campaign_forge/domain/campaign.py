"""Campaigns: a saved brief, the runs that generate for it, and the versions of its content.

A campaign outlives its runs. A run fills or refreshes the campaign's content items; every
text a run or a person writes becomes a new :class:`ContentVersion`, and no version is ever
changed (ADR-041).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import date, datetime
from enum import Enum
from typing import Annotated, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..models import (
    MAX_AUDIENCE_LEN,
    MAX_CHANNELS,
    MAX_DESCRIPTION_LEN,
    MAX_LINE_LEN,
    MAX_NAME_LEN,
    CampaignBrief,
    ChannelStr,
    split_channels,
)
from .artifacts import ARTIFACT_KIND_PATTERN, Artifact
from .brief import OPTION_LABELS, Budget, DurationWeeks, Exclusions, KeyMessages, Objective
from .language import LanguageTag

CampaignName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LEN)
]
_Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_LINE_LEN)]


class CampaignStatus(str, Enum):
    """Where a campaign is in its life.

    It becomes ``planned`` when a plan is approved. A person says when it is ``active`` and
    ``completed`` (ADR-049).
    """

    DRAFT = "draft"
    PLANNED = "planned"
    ACTIVE = "active"
    COMPLETED = "completed"


class ReviewStatus(str, Enum):
    """Whether the newest version of a text may be published."""

    DRAFT = "draft"
    APPROVED = "approved"


class VersionOrigin(str, Enum):
    """Who wrote a version."""

    GENERATED = "generated"
    EDITED = "edited"
    RESTORED = "restored"
    #: Taken over from the campaign that this one is a copy of.
    COPIED = "copied"
    #: The old value of a fact was replaced in it (ADR-048).
    CORRECTED = "corrected"
    #: The model changed the text as a person asked.
    REFINED = "refined"
    #: A person picked one of several options that the model wrote.
    VARIATION = "variation"


#: What a text is written from. A change to one of them makes the text outdated.
Setting = Literal["brief", "brand", "sources"]


class Keep(Enum):
    """The default of an argument that changes a value which may also become ``None``."""

    KEEP = "keep"


KEEP = Keep.KEEP


class AudienceUse(BaseModel):
    """The saved audience whose text a campaign took over, as it was then (ADR-055)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    revision: int = Field(ge=1)


class BriefDraft(BaseModel):
    """A :class:`CampaignBrief` that may still have gaps, so it can be saved while typing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    product_name: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=MAX_NAME_LEN)
    ] = ""
    product_description: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=MAX_DESCRIPTION_LEN)
    ] = ""
    target_audience: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=MAX_AUDIENCE_LEN)
    ] = ""
    goal: _Line = ""
    tone: _Line = ""
    channels: list[ChannelStr] = Field(default_factory=list, max_length=MAX_CHANNELS)
    objective: Objective | None = None
    budget: Budget | None = None
    duration_weeks: DurationWeeks | None = None
    key_messages: KeyMessages = Field(default_factory=list)
    exclusions: Exclusions = Field(default_factory=list)
    language: LanguageTag = None

    @field_validator("channels", mode="before")
    @classmethod
    def _split(cls, value: object) -> list[str]:
        return split_channels(value)

    def missing(self) -> list[str]:
        """The fields that a brief needs and this draft does not have yet."""
        required = (name for name in type(self).model_fields if name not in OPTION_LABELS)
        return [name for name in required if not getattr(self, name)]

    def brief(self) -> CampaignBrief:
        """The finished brief. Only valid when nothing is :meth:`missing`."""
        return CampaignBrief.model_validate(self.model_dump())

    def digest(self) -> str:
        """Identifies the content of the brief: the same text gives the same digest.

        An optional field counts only when it is set. A brief from before the field existed
        keeps its digest, and its texts stay up to date.
        """
        unset = {name for name in OPTION_LABELS if not getattr(self, name)}
        return hashlib.sha256(self.model_dump_json(exclude=unset).encode("utf-8")).hexdigest()[:16]


def changed_settings(before: str, now: str) -> tuple[Setting, ...]:
    """What differs between two results of :meth:`Campaign.settings_digest`."""
    settings: tuple[Setting, ...] = get_args(Setting)
    parts = ((digest.split("+") + ["", ""])[: len(settings)] for digest in (before, now))
    return tuple(s for s, old, new in zip(settings, *parts, strict=True) if old != new)


class CampaignDates(BaseModel):
    """When the campaign runs. The last day belongs to it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def _in_order(self) -> CampaignDates:
        if self.start and self.end and self.end < self.start:
            raise ValueError("the campaign ends before it starts")
        return self


class Campaign(BaseModel):
    """A saved campaign. ``revision`` grows with every change a person makes to it."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    #: The built-in workflow that generates its content.
    workflow: str
    status: CampaignStatus = CampaignStatus.DRAFT
    brief: BriefDraft = BriefDraft()
    skip_steps: tuple[str, ...] = ()
    #: The key of the brand profile that its texts follow.
    brand_id: str | None = None
    #: Where the audience in the brief comes from. The brief has its own copy of the text.
    audience: AudienceUse | None = None
    dates: CampaignDates = CampaignDates()
    #: Identifies what its sources say (ADR-071). ``None``: it has none.
    sources_digest: str | None = None
    revision: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime
    #: Since when it is hidden from the table.
    archived_at: datetime | None = None

    def settings_digest(self, brands: Mapping[str, str]) -> str:
        """Identifies what its texts are written from now: the brief, and the brand and the
        sources if any, as ``brief+brand+sources``.

        ``brands`` has the digest of every stored brand by its key. What is not there at the end
        is left out, so a campaign with a brief alone has the digest of its brief, as in the
        versions before brands and sources.
        """
        brand = brands.get(self.brand_id or "", "")
        return "+".join((self.brief.digest(), brand, self.sources_digest or "")).rstrip("+")


class CampaignRun(BaseModel):
    """A run that generated for a campaign, as far as the campaign knows it.

    ``status`` is the run's last known state. ``settled`` means that nothing can come from
    the run any more, so the campaign need not ask for it again.
    """

    model_config = ConfigDict(frozen=True)

    run_id: str
    campaign_id: str
    brief_digest: str
    status: str
    settled: bool
    started_at: datetime


class ContentItem(BaseModel):
    """One deliverable of a campaign, such as its email sequence."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    #: The workflow output that fills it, e.g. ``email``.
    name: str
    kind: str = Field(pattern=ARTIFACT_KIND_PATTERN)
    created_at: datetime


class ContentVersion(BaseModel):
    """One state of a content item. Versions are only added, never changed."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    number: int = Field(ge=1)
    #: The text with its claims, its evidence, and who wrote it.
    artifact: Artifact
    origin: VersionOrigin
    #: What it was written from (:meth:`Campaign.settings_digest`).
    brief_digest: str
    #: The run that generated it, or brought an older version back.
    run_id: str | None = None
    #: The offline demo wrote it, or the text it was edited or restored from.
    simulated: bool = False
    #: The version that a restored one repeats.
    restored_from: int | None = None
    note: str = Field(default="", max_length=500)
    created_at: datetime
    #: The name of the member who edited, restored or picked it. Empty if a run made it, and
    #: for the user of the computer and an API key.
    saved_by: str | None = None
    #: Whether the score of the critic of its run reached the limit of the step. ``None``: no
    #: critic judged this version, for example because a person wrote it.
    critic_passed: bool | None = None
