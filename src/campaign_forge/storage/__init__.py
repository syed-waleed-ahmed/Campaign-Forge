"""Campaigns, their content, browser sessions and custom workflows in SQLite (ADR-041).

The tables live in the memory database (``CF_MEMORY_DB``), so one file holds what a user
keeps. :mod:`.database` opens it and applies the numbered migrations.
"""

from __future__ import annotations

from .activity import ActivityStore
from .assistant import Answer, AssistantStore
from .audiences import AudienceStore
from .brand_checks import BrandCheckStore
from .campaigns import CampaignExtent, CampaignPage, CampaignRow, CampaignStore, Output
from .database import Database
from .deliveries import DeliveryStore
from .facts import FactStore
from .learning import CriticVerdict, LearningStore
from .members import MemberStore
from .migrations import MIGRATIONS, Migration
from .options import OptionStore
from .performance import PerformanceStore
from .reviews import ReviewStore
from .sessions import SessionStore
from .sources import SourceStore
from .workflows import WorkflowStore

__all__ = [
    "MIGRATIONS",
    "ActivityStore",
    "Answer",
    "AssistantStore",
    "AudienceStore",
    "BrandCheckStore",
    "CampaignExtent",
    "CampaignPage",
    "CampaignRow",
    "CampaignStore",
    "CriticVerdict",
    "Database",
    "DeliveryStore",
    "FactStore",
    "LearningStore",
    "MemberStore",
    "Migration",
    "OptionStore",
    "Output",
    "PerformanceStore",
    "ReviewStore",
    "SessionStore",
    "SourceStore",
    "WorkflowStore",
]
