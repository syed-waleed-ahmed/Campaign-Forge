"""The agent library: one module per subject, one output contract per agent.

``docs/AGENT_CATALOG.md`` describes each agent. ``LIBRARY_AGENTS`` is what the registry gets.
"""

from __future__ import annotations

from typing import Literal

from ...core.registry import AgentRegistry
from .analytics import CroAdvisorAgent, ExperimentDesignerAgent, PerformanceAnalystAgent
from .brand import BrandConsistencyAgent, BrandStrategistAgent
from .content import AdCopyAgent, CopywriterAgent, EmailMarketingAgent, SocialMediaAgent
from .creative import ArtDirectionAgent
from .critic import CriticAgent
from .options import OptionWriterAgent
from .quality import FactCheckerAgent, JudgeVerdict, ScoringCriticAgent, rubric_score
from .reporting import CampaignReporterAgent
from .research import AudienceResearchAgent, CompetitorResearchAgent, MarketResearchAgent
from .safety import SafetyReviewerAgent
from .seo import KeywordResearchAgent, SeoContentPlannerAgent, SeoOptimizerAgent
from .strategy import (
    FunnelStrategistAgent,
    GrowthStrategistAgent,
    MarketingStrategistAgent,
    PositioningAgent,
)
from .web_content import (
    BlogWriterAgent,
    LandingPageAgent,
    ProductDescriptionAgent,
    RepurposerAgent,
)

LIBRARY_AGENTS: tuple[type, ...] = (
    AudienceResearchAgent,
    MarketResearchAgent,
    CompetitorResearchAgent,
    PositioningAgent,
    MarketingStrategistAgent,
    FunnelStrategistAgent,
    GrowthStrategistAgent,
    BrandStrategistAgent,
    CopywriterAgent,
    AdCopyAgent,
    SocialMediaAgent,
    EmailMarketingAgent,
    LandingPageAgent,
    ProductDescriptionAgent,
    RepurposerAgent,
    BlogWriterAgent,
    ArtDirectionAgent,
    OptionWriterAgent,
    KeywordResearchAgent,
    SeoContentPlannerAgent,
    SeoOptimizerAgent,
    ExperimentDesignerAgent,
    PerformanceAnalystAgent,
    CroAdvisorAgent,
    CriticAgent,
    FactCheckerAgent,
    BrandConsistencyAgent,
    SafetyReviewerAgent,
    CampaignReporterAgent,
)


#: The two ways to review a text (``CF_CRITIC``): yes/no questions, or scores from 1 to 5.
CriticKind = Literal["checklist", "scores"]


def register_library_agents(registry: AgentRegistry, *, critic: CriticKind = "checklist") -> None:
    """Register every agent of the library, with the chosen critic."""
    for agent_cls in LIBRARY_AGENTS:
        scoring = agent_cls is CriticAgent and critic == "scores"
        registry.register(ScoringCriticAgent if scoring else agent_cls)


__all__ = [
    "LIBRARY_AGENTS",
    "AdCopyAgent",
    "ArtDirectionAgent",
    "AudienceResearchAgent",
    "BlogWriterAgent",
    "BrandConsistencyAgent",
    "BrandStrategistAgent",
    "CampaignReporterAgent",
    "CompetitorResearchAgent",
    "CopywriterAgent",
    "CriticAgent",
    "CriticKind",
    "CroAdvisorAgent",
    "EmailMarketingAgent",
    "ExperimentDesignerAgent",
    "FactCheckerAgent",
    "FunnelStrategistAgent",
    "GrowthStrategistAgent",
    "JudgeVerdict",
    "KeywordResearchAgent",
    "LandingPageAgent",
    "MarketResearchAgent",
    "MarketingStrategistAgent",
    "OptionWriterAgent",
    "PerformanceAnalystAgent",
    "PositioningAgent",
    "ProductDescriptionAgent",
    "RepurposerAgent",
    "SafetyReviewerAgent",
    "ScoringCriticAgent",
    "SeoContentPlannerAgent",
    "SeoOptimizerAgent",
    "SocialMediaAgent",
    "register_library_agents",
    "rubric_score",
]
