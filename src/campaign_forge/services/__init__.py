"""The application service layer (ADR-034): one place for what interfaces do.

* :class:`RunService` starts, tracks and controls runs (background threads, run
  history, a cap on active runs). :class:`RunSlots` caps runs across services.
* :class:`CampaignService` plans, generates and edits saved campaigns (ADR-041), and
  :class:`SessionService` signs a browser in (ADR-043). :class:`CampaignManager` copies,
  archives and deletes them, and finds what needs a person (ADR-054).
* :class:`MemberService` invites the people of a workspace and signs them in (ADR-073).
* :class:`FactService` keeps the fact sheet of a campaign and corrects old values (ADR-048);
  :class:`LaunchService` approves texts and takes a campaign live (ADR-049).
* :class:`ResultsService` keeps imported results (ADR-056), and :class:`PublishingService`
  makes links, a calendar and files for other tools (ADR-057).
* :class:`LearningService` counts what people changed in the texts (ADR-067).
* :mod:`.live` holds the public demo's live-mode caps (ADR-037).
* :class:`Platform` covers agents, workflows (built-in and per-tenant custom),
  runs, providers and status. The API is a thin HTTP mapping over it, and an
  architecture rule keeps it that way.
"""

from __future__ import annotations

from .campaigns import CampaignService
from .catalog import MAX_CUSTOM_WORKFLOWS, CatalogEntry, WorkflowCatalog
from .facts import FactService
from .launch import LaunchService
from .learning import LearningService
from .live import LiveLimits, LiveQuota
from .manage import CampaignManager
from .members import MemberLink, MemberService
from .plans import customize, tighten
from .platform import Execution, Platform, ProviderInfo, RunOptions
from .publishing import PublishingService
from .results import ResultsService
from .reviews import ReviewService
from .runs import RunService, RunSlots
from .sessions import LoginLinks, SessionService

__all__ = [
    "MAX_CUSTOM_WORKFLOWS",
    "CampaignManager",
    "CampaignService",
    "CatalogEntry",
    "Execution",
    "FactService",
    "LaunchService",
    "LearningService",
    "LiveLimits",
    "LiveQuota",
    "LoginLinks",
    "MemberLink",
    "MemberService",
    "Platform",
    "ProviderInfo",
    "PublishingService",
    "ResultsService",
    "ReviewService",
    "RunOptions",
    "RunService",
    "RunSlots",
    "SessionService",
    "WorkflowCatalog",
    "customize",
    "tighten",
]
