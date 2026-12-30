"""The agent library: one module per subject, one output contract per agent.

``docs/AGENT_CATALOG.md`` describes each agent. ``LIBRARY_AGENTS`` is what the registry gets.
"""

from __future__ import annotations

from ...core.registry import AgentRegistry
from .analytics import CroAdvisorAgent, ExperimentDesignerAgent, PerformanceAnalystAgent
from .brand import BrandConsistencyAgent, BrandStrategistAgent
from .content import AdCopyAgent, CopywriterAgent, EmailMarketingAgent, SocialMediaAgent
from .creative import ArtDirectionAgent
from .critic import CriticAgent
from .options import OptionWriterAgent
from .planner import PlannerAgent
from .quality import FactCheckerAgent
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
    PlannerAgent,
)


def register_library_agents(registry: AgentRegistry) -> None:
    """Register every agent of the library."""
    for agent_cls in LIBRARY_AGENTS:
        registry.register(agent_cls)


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
    "CroAdvisorAgent",
    "EmailMarketingAgent",
    "ExperimentDesignerAgent",
    "FactCheckerAgent",
    "FunnelStrategistAgent",
    "GrowthStrategistAgent",
    "KeywordResearchAgent",
    "LandingPageAgent",
    "MarketResearchAgent",
    "MarketingStrategistAgent",
    "OptionWriterAgent",
    "PerformanceAnalystAgent",
    "PlannerAgent",
    "PositioningAgent",
    "ProductDescriptionAgent",
    "RepurposerAgent",
    "SafetyReviewerAgent",
    "SeoContentPlannerAgent",
    "SeoOptimizerAgent",
    "SocialMediaAgent",
    "register_library_agents",
]
