"""Contract of the campaign report."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..fields import Short

REPORT_KIND = "report.campaign_brief@1"
#: Separates a report's model-written narrative from the deliverables code appends.
REPORT_DIVIDER = "---\n\n# Deliverables"


class CampaignReport(BaseModel):
    title: Short
    markdown: str = Field(min_length=1)
    missing_inputs: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    def digest(self) -> str:
        return f"{self.title} ({len(self.markdown.split())} words)"
