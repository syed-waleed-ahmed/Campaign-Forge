"""Campaigns, their content, browser sessions and custom workflows in SQLite (ADR-041).

The tables live in the memory database (``CF_MEMORY_DB``), so one file holds what a user
keeps. :mod:`.database` opens it and applies the numbered migrations.
"""

from __future__ import annotations

from .activity import ActivityStore
from .campaigns import CampaignPage, CampaignRow, CampaignStore, Output
from .database import Database
from .facts import FactStore
from .learning import CriticVerdict, LearningStore
from .migrations import MIGRATIONS, Migration
from .reviews import ReviewStore
from .sessions import SessionStore
from .workflows import WorkflowStore

__all__ = [
    "MIGRATIONS",
    "ActivityStore",
    "CampaignPage",
    "CampaignRow",
    "CampaignStore",
    "CriticVerdict",
    "Database",
    "FactStore",
    "LearningStore",
    "Migration",
    "Output",
    "ReviewStore",
    "SessionStore",
    "WorkflowStore",
]
