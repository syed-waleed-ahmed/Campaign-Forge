"""Campaigns, their content, browser sessions and custom workflows in SQLite (ADR-041).

The tables live in the memory database (``CF_MEMORY_DB``), so one file holds what a user
keeps. :mod:`.database` opens it and applies the numbered migrations.
"""

from __future__ import annotations

from .campaigns import CampaignPage, CampaignRow, CampaignStore, Output
from .database import Database
from .migrations import MIGRATIONS, Migration
from .performance import PerformanceStore
from .sessions import SessionStore
from .workflows import WorkflowStore

__all__ = [
    "MIGRATIONS",
    "CampaignPage",
    "CampaignRow",
    "CampaignStore",
    "Database",
    "Migration",
    "Output",
    "PerformanceStore",
    "SessionStore",
    "WorkflowStore",
]
