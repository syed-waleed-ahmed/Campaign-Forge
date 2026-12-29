"""What the campaign table is asked for: its filters, its order, and a place in it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .campaign import CampaignStatus

CampaignSort = Literal["updated", "name", "created"]


@dataclass(frozen=True)
class CampaignQuery:
    """What the table shows. ``search`` finds campaigns with every word in name or product."""

    search: str = ""
    status: CampaignStatus | None = None
    workflow: str | None = None
    #: The archived campaigns instead of the others.
    archived: bool = False
    #: The names from A to Z; the last change and the start of work with the newest first.
    sort: CampaignSort = "updated"


@dataclass(frozen=True)
class Position:
    """Where a page ends: its last campaign, and the last change that it knew."""

    value: str
    id: str
    seen: str
