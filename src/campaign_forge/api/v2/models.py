"""Requests and responses of ``/api/v2``, and how they are made from the service's objects."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...domain.campaign import (
    AudienceUse,
    BriefDraft,
    CampaignName,
    CampaignStatus,
    ContentVersion,
    Setting,
    VersionOrigin,
)
from ...domain.notes import NoteSource
from ...exports import artifact_markdown, is_simulated, markdown_to_html
from ...services.campaigns import (
    CampaignLine,
    CampaignPlan,
    CampaignType,
    CampaignView,
    Comparison,
    Content,
    RunState,
    field_limits,
)
from ...services.catalog import DEFAULT_CAMPAIGN

RunStatusName = Literal[
    "starting",
    "pending",
    "planning",
    "running",
    "waiting_for_approval",
    "paused",
    "failed",
    "completed",
    "cancelled",
    "interrupted",
]


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #
class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CampaignCreate(_Request):
    name: CampaignName
    workflow: str = Field(default=DEFAULT_CAMPAIGN, description="A type from /campaign-types.")
    brief: BriefDraft = Field(default=BriefDraft(), description="May have gaps until you generate.")
    brand_id: str | None = Field(default=None, description="The brand that the texts follow.")
    audience: AudienceUse | None = Field(
        default=None,
        description="The saved audience whose `brief_text` you put into the brief.",
    )


class CampaignUpdate(_Request):
    """What to change. Fields that are left out stay as they are."""

    revision: int = Field(ge=1, description="The revision you read. An older one gets 409.")
    name: CampaignName | None = None
    workflow: str | None = None
    brief: BriefDraft | None = None
    skip_steps: list[str] | None = Field(
        default=None, max_length=50, description="Optional steps that the run leaves out."
    )
    brand_id: str | None = Field(default=None, description="`null` takes the brand away.")
    audience: AudienceUse | None = Field(default=None, description="`null` takes it away.")


class GenerateRequest(_Request):
    revision: int = Field(ge=1, description="The revision whose plan you approve.")


class EditRequest(_Request):
    base_version: int = Field(ge=1, description="The version you edited. An older one gets 409.")
    data: dict[str, Any] = Field(description="Every field of the text, as changed by you.")
    note: str = Field(default="", max_length=500)


class RestoreRequest(_Request):
    base_version: int = Field(ge=1, description="The newest version you know of.")


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #
class SessionInfo(BaseModel):
    user: Literal["local", "api_key"]
    expires_at: datetime | None = Field(description="Empty for a request with an API key.")
    provider: str
    simulated: bool = Field(description="The offline demo answers, not a model.")
    version: str


class DeliverableInfo(BaseModel):
    name: str
    kind: str
    title: str


class CampaignTypeInfo(BaseModel):
    id: str
    name: str
    description: str
    deliverables: list[DeliverableInfo]
    takes_brand: bool = Field(description="Whether its texts can follow a brand.")


class CampaignSummary(BaseModel):
    id: str
    name: str
    product: str = Field(description="From the brief. Empty until it is filled in.")
    workflow: str
    status: CampaignStatus
    run_status: RunStatusName | None
    items: int
    outdated: int = Field(description="Items written with an older brief or brand.")
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class CampaignList(BaseModel):
    campaigns: list[CampaignSummary]
    next: str | None = Field(description="Send it as `cursor` for the next page.")


class RunStep(BaseModel):
    id: str
    name: str
    status: str
    detail: str | None
    error: str | None


class RunInfo(BaseModel):
    id: str
    status: RunStatusName
    running: bool
    reason: str | None = Field(description="Why it has this status, for example why it paused.")
    error: str | None
    resume_after: float | None = Field(description="Seconds the provider asked to wait.")
    can_resume: bool
    can_cancel: bool
    simulated: bool
    started_at: datetime
    llm_calls: int
    total_tokens: int
    usage_complete: bool
    steps: list[RunStep]


class ContentSummary(BaseModel):
    id: str
    name: str
    title: str
    kind: str
    version: int
    origin: VersionOrigin
    outdated: bool
    outdated_by: list[Setting] = Field(description="What has changed since it was written.")
    simulated: bool
    updated_at: datetime


class CampaignBrand(BaseModel):
    id: str
    name: str | None = Field(description="Empty if the brand was deleted. Then choose another.")


class CampaignDetail(BaseModel):
    id: str
    name: str
    workflow: str
    status: CampaignStatus
    revision: int
    brief: BriefDraft
    missing: list[str] = Field(description="Fields the brief needs before you can generate.")
    skip_steps: list[str]
    brand: CampaignBrand | None
    audience: AudienceUse | None = Field(
        description="The saved audience that the brief started from, and in which revision."
    )
    run: RunInfo | None
    content: list[ContentSummary]
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class PlanStep(BaseModel):
    id: str
    name: str
    description: str
    optional: bool
    status: Literal["runs", "skipped", "not_needed"]


class PlanInfo(BaseModel):
    revision: int
    steps: list[PlanStep]
    deliverables: list[DeliverableInfo]
    expected_calls: int = Field(description="Model calls if no text needs a revision.")
    max_calls: int = Field(description="The run pauses here.")
    max_tokens: int
    provider: str
    simulated: bool
    data_use_notice: str | None


class LimitInfo(BaseModel):
    max: int
    recommended: int | None


class VersionInfo(BaseModel):
    number: int
    origin: VersionOrigin
    restored_from: int | None
    note: str
    simulated: bool
    model: str | None = Field(description="The model that wrote it. Empty for an edit.")
    created_at: datetime


class NoteInfo(BaseModel):
    source: NoteSource = Field(
        description="Which check wrote it. `claim`: a risky phrase. `brand`: a banned term."
    )
    path: str = Field(description="The field in `data`, e.g. `emails.1.body`.")
    quote: str = Field(description="The words it is about, as they are in the field.")
    message: str


class ContentDetail(BaseModel):
    id: str
    name: str
    title: str
    kind: str
    newest_version: int
    outdated: bool
    outdated_by: list[Setting] = Field(description="What has changed since it was written.")
    version: VersionInfo
    data: dict[str, Any]
    html: str = Field(description="The text for reading. Markup in it was written by the server.")
    limits: dict[str, LimitInfo] = Field(
        description="Lengths of the fields of one email. Empty for kinds without an editor."
    )
    notes: list[NoteInfo] = Field(
        description="What to check before publishing. Advice from code; it blocks nothing."
    )


class TextSegment(BaseModel):
    op: Literal["same", "removed", "added"]
    text: str


class FieldChangeInfo(BaseModel):
    path: str = Field(description="The place in the data, e.g. `emails.1.subject`.")
    change: Literal["changed", "added", "removed"]
    segments: list[TextSegment]


class ComparisonInfo(BaseModel):
    old: VersionInfo
    new: VersionInfo
    changes: list[FieldChangeInfo]
    same: int = Field(description="How many fields are the same in both versions.")


# --------------------------------------------------------------------------- #
# Mapping
# --------------------------------------------------------------------------- #
def type_info(kind: CampaignType) -> CampaignTypeInfo:
    return CampaignTypeInfo.model_validate(kind, from_attributes=True)


def campaign_summary(line: CampaignLine) -> CampaignSummary:
    campaign = line.campaign
    return CampaignSummary.model_validate(
        {
            **campaign.model_dump(exclude={"brief", "brand_id", "audience"}),
            "product": campaign.brief.product_name,
            "run_status": line.run_status,
            "items": line.items,
            "outdated": line.outdated,
        }
    )


def run_info(state: RunState) -> RunInfo:
    record = state.record
    return RunInfo.model_validate(
        {
            "id": state.run.run_id,
            "status": state.status,
            "running": state.running,
            "reason": record.status_reason if record else None,
            "error": state.error,
            "resume_after": record.resume_after if record else None,
            "can_resume": state.can_resume,
            "can_cancel": state.can_cancel,
            "simulated": is_simulated(record) if record else False,
            "started_at": state.run.started_at,
            "llm_calls": record.llm_calls if record else 0,
            "total_tokens": record.usage.total_tokens if record else 0,
            "usage_complete": record.usage.complete if record else True,
            "steps": [
                {
                    "id": s.step_id,
                    "name": state.step_names.get(s.step_id, s.step_id),
                    "status": s.status.value,
                    "detail": s.detail,
                    "error": s.error,
                }
                for s in (record.steps.values() if record else ())
            ],
        }
    )


def campaign_detail(view: CampaignView) -> CampaignDetail:
    campaign = view.campaign
    return CampaignDetail(
        id=campaign.id,
        name=campaign.name,
        workflow=campaign.workflow,
        status=campaign.status,
        revision=campaign.revision,
        brief=campaign.brief,
        missing=campaign.brief.missing(),
        skip_steps=list(campaign.skip_steps),
        brand=CampaignBrand(
            id=campaign.brand_id, name=view.brand.profile.name if view.brand else None
        )
        if campaign.brand_id
        else None,
        audience=campaign.audience,
        run=run_info(view.run) if view.run else None,
        content=[
            ContentSummary(
                id=c.item.id,
                name=c.item.name,
                title=c.title,
                kind=c.item.kind,
                version=c.version.number,
                origin=c.version.origin,
                outdated=c.outdated,
                outdated_by=list(c.outdated_by),
                simulated=c.version.simulated,
                updated_at=c.version.created_at,
            )
            for c in view.content
        ],
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        archived_at=campaign.archived_at,
    )


def plan_info(
    plan: CampaignPlan, *, revision: int, provider: str, simulated: bool, notice: str | None
) -> PlanInfo:
    return PlanInfo(
        revision=revision,
        steps=[PlanStep.model_validate(step, from_attributes=True) for step in plan.steps],
        deliverables=[
            DeliverableInfo.model_validate(d, from_attributes=True) for d in plan.deliverables
        ],
        expected_calls=plan.expected_calls,
        max_calls=plan.max_calls,
        max_tokens=plan.max_tokens,
        provider=provider,
        simulated=simulated,
        data_use_notice=notice,
    )


def version_info(version: ContentVersion) -> VersionInfo:
    return VersionInfo(
        number=version.number,
        origin=version.origin,
        restored_from=version.restored_from,
        note=version.note,
        simulated=version.simulated,
        model=version.artifact.produced_by.model,
        created_at=version.created_at,
    )


def content_detail(content: Content) -> ContentDetail:
    artifact = content.version.artifact
    return ContentDetail(
        id=content.item.id,
        name=content.item.name,
        title=content.title,
        kind=content.item.kind,
        newest_version=content.newest,
        outdated=content.outdated,
        outdated_by=list(content.outdated_by),
        version=version_info(content.version),
        data=artifact.data,
        html=markdown_to_html(artifact_markdown(artifact)),
        limits={
            name: LimitInfo(max=limit.max, recommended=limit.recommended)
            for name, limit in field_limits(content.item.kind).items()
        },
        notes=[NoteInfo.model_validate(note, from_attributes=True) for note in content.notes()],
    )


def comparison_info(comparison: Comparison) -> ComparisonInfo:
    return ComparisonInfo(
        old=version_info(comparison.old),
        new=version_info(comparison.new),
        changes=[
            FieldChangeInfo.model_validate(change, from_attributes=True)
            for change in comparison.difference.changes
        ],
        same=comparison.difference.same,
    )
