"""What happened to a campaign, and what a person decided about its texts (ADR-049)."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Approval(BaseModel):
    """A person has read one version of a text and wants to publish it.

    It belongs to that version, so a new version is not approved. ``brief_digest`` stands for
    the brief and the brand at that moment (:meth:`Campaign.settings_digest`): a text for an
    older brief that was approved since then is fine.
    """

    model_config = ConfigDict(frozen=True)

    item_id: str
    version: int = Field(ge=1)
    brief_digest: str
    approved_at: datetime
    #: The name of the member. Empty for the user of the computer and for an API key.
    approved_by: str | None = None


class AcceptedNote(BaseModel):
    """A figure or a merge field that a person has marked as right, although code noted it."""

    model_config = ConfigDict(frozen=True)

    id: str
    #: The text it is right in, or ``None`` for every text of the campaign.
    item_id: str | None
    #: What it means, whatever its notation.
    key: str
    quote: str
    created_at: datetime


class ActivityKind(str, Enum):
    CREATED = "created"
    BRIEF_CHANGED = "brief_changed"
    #: With ``item_id``: it only changes this text, as a person asked.
    RUN_STARTED = "run_started"
    #: The run is over, or it paused. ``status`` says which.
    RUN_STOPPED = "run_stopped"
    TEXT_EDITED = "text_edited"
    TEXT_RESTORED = "text_restored"
    #: A fact changed, and its old value was replaced in a text.
    TEXT_CORRECTED = "text_corrected"
    #: The model changed the text as a person asked.
    TEXT_REFINED = "text_refined"
    #: A person picked one of several options that the model wrote.
    TEXT_PICKED = "text_picked"
    TEXT_APPROVED = "text_approved"
    APPROVAL_WITHDRAWN = "approval_withdrawn"
    FACT_ADDED = "fact_added"
    FACT_CHANGED = "fact_changed"
    FACT_REMOVED = "fact_removed"
    #: ``note`` is the title of the source.
    SOURCE_ADDED = "source_added"
    SOURCE_CHANGED = "source_changed"
    SOURCE_REMOVED = "source_removed"
    STATUS_CHANGED = "status_changed"
    ARCHIVED = "archived"
    #: Back in the table of campaigns.
    UNARCHIVED = "unarchived"
    RESULTS_IMPORTED = "results_imported"
    IMPORT_DELETED = "import_deleted"
    #: Another program took a text or a part of it, or it was given up. ``note`` says why.
    TEXT_DELIVERED = "text_delivered"
    DELIVERY_FAILED = "delivery_failed"
    #: Nobody knows if it arrived.
    DELIVERY_UNKNOWN = "delivery_unknown"


class ActivityEntry(BaseModel):
    """What happened. Only the fields that belong to its kind are filled."""

    model_config = ConfigDict(frozen=True)

    kind: ActivityKind
    #: ``program``: it happened by itself, such as the end of a run.
    by: Literal["person", "program"] = "person"
    #: The name of the member who did it, or who sent the text that the program delivered.
    #: Empty for anything else of the program, and where nobody has a name: the user of the
    #: computer, and an API key.
    person: str | None = None
    item_id: str | None = None
    version: int | None = None
    run_id: str | None = None
    #: The new status of the campaign or of the run. Of a delivery: what was made, a draft or
    #: a scheduled post.
    status: str | None = None
    #: What the person wrote about it: the note of an edit, the reason of a launch. For an
    #: import it is the name of the file, for a source its title.
    note: str = ""
    #: The name of the campaign that a new one is a copy of.
    copy_of: str | None = None
    #: How many points of the launch check were open when the campaign went live.
    open_points: int | None = None
    #: The fields of the campaign that changed.
    fields: tuple[str, ...] = ()
    #: Where a delivery went. ``None``: to the webhook.
    destination: str | None = None
    #: The post or the email that it was, from 1.
    part: int | None = None
    #: The label of a fact, and its value before and after.
    fact: str | None = None
    before: str | None = None
    after: str | None = None


class Activity(ActivityEntry):
    """An entry of the campaign's log. The log only grows."""

    id: int
    at: datetime
