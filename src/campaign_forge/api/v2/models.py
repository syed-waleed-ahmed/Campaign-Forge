"""Requests and responses of ``/api/v2``, and how they are made from the service's objects."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...domain.brief import duration_problem
from ...domain.campaign import (
    AudienceUse,
    BriefDraft,
    CampaignDates,
    CampaignName,
    CampaignStatus,
    ContentVersion,
    ReviewStatus,
    Setting,
    VersionOrigin,
)
from ...domain.members import Permission, Role
from ...domain.notes import NoteSource, RuleState
from ...domain.refine import OptionRequest, TextChange
from ...exports import artifact_markdown, is_simulated, markdown_to_html
from ...services.campaigns import (
    CampaignLine,
    CampaignPlan,
    CampaignType,
    CampaignView,
    Comparison,
    Content,
    EarlierRun,
    RunState,
    TextCheck,
)
from ...services.catalog import DEFAULT_CAMPAIGN
from ...services.limits import limits_of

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
    skip_steps: list[str] = Field(
        default=[], max_length=50, description="Optional steps that the run leaves out."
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
    dates: CampaignDates | None = Field(
        default=None, description="Both days. One that is left out is cleared."
    )


class GenerateRequest(_Request):
    revision: int = Field(ge=1, description="The revision whose plan you approve.")
    fresh: bool = Field(default=False, description="Take nothing over from earlier runs.")
    only: str | None = Field(
        default=None, max_length=100, description="The name of the one text to write again."
    )
    expected_calls: int | None = Field(
        default=None,
        ge=0,
        description="What the plan said. If the run would now need another number: 409.",
    )


class EditRequest(_Request):
    base_version: int = Field(ge=1, description="The version you edited. An older one gets 409.")
    data: dict[str, Any] = Field(description="Every field of the text, as changed by you.")
    note: str = Field(default="", max_length=500)


class CheckRequest(_Request):
    data: dict[str, Any] = Field(description="Every field of the text, as it is right now.")


class RestoreRequest(_Request):
    base_version: int = Field(ge=1, description="The newest version you know of.")


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #
class SessionInfo(BaseModel):
    user: Literal["local", "api_key", "member"]
    name: str | None = Field(description="Of a member.")
    role: Role | None = Field(description="Of a member.")
    permissions: list[Permission] = Field(
        description="What you may do. `approve`: also release a waiting step and set a campaign "
        "live. `delete`: a campaign for good. `members`: manage them."
    )
    has_members: bool = Field(description="The workspace has members, so names can be seen.")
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
    brief_options: list[str] = Field(
        description="The optional fields of the brief that this type uses. Others change nothing."
    )


class CampaignSummary(BaseModel):
    id: str
    name: str
    product: str = Field(description="From the brief. Empty until it is filled in.")
    workflow: str
    status: CampaignStatus
    run_status: RunStatusName | None
    items: int
    outdated: int = Field(
        description="Items that depend on something that has changed in the brief or the brand."
    )
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class CampaignList(BaseModel):
    campaigns: list[CampaignSummary]
    next: str | None = Field(description="Send it as `cursor` for the next page.")


class RunReference(BaseModel):
    id: str
    started_at: datetime


class RunStep(BaseModel):
    id: str
    name: str
    status: str
    detail: str | None
    error: str | None
    taken_from: RunReference | None = Field(description="The earlier run that did this step.")


class ChangeInfo(BaseModel):
    """What a person asked for in one text."""

    content_id: str
    part: str = Field(description="Empty: the whole text.")
    instruction: str
    options: int | None = Field(description="How many options to choose from. Null: a change.")


class RunInfo(BaseModel):
    id: str
    change: ChangeInfo | None = Field(description="Set if the run is only for one text.")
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
    texts: list[str] = Field(description="The names of the texts that are finished so far.")
    steps: list[RunStep]


class ContentSummary(BaseModel):
    id: str
    name: str
    title: str
    kind: str
    version: int
    origin: VersionOrigin
    outdated: bool = Field(
        description="What it was written from has changed since, and since it was approved."
    )
    outdated_by: list[Setting] = Field(description="What has changed. Empty: not outdated.")
    review: ReviewStatus | None = Field(
        description="Of the newest version. Empty: nobody publishes this, so it needs no approval."
    )
    simulated: bool
    critic_passed: bool | None = Field(
        description="Whether the critic of the run gave the newest version a score at or above "
        "the limit. Advice of a model. Empty: no critic judged it, e.g. a person wrote it."
    )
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
    dates: CampaignDates
    duration_problem: str | None = Field(
        description="Why the dates and `duration_weeks` of the brief differ by a week or more. "
        "It is advice: nothing is changed or refused."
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
    status: Literal["runs", "taken_over", "skipped", "not_needed", "left_out"]
    taken_from: RunReference | None = Field(description="The earlier run that did this step.")
    edited: bool = Field(description="A person edited the result. Later steps read their text.")


class PlannedTextInfo(DeliverableInfo):
    change: Literal["written", "kept", "returns"] = Field(
        description="`returns`: a version that is right again becomes the newest. It is an older "
        "one, or the newest itself if that was written for other settings."
    )
    edited: bool = Field(description="The newest version is a person's. It is never deleted.")


class PlanInfo(BaseModel):
    revision: int
    steps: list[PlanStep]
    deliverables: list[PlannedTextInfo]
    expected_calls: int = Field(description="Model calls if no text needs a revision.")
    all_calls: int = Field(description="The same if nothing is taken over from earlier runs.")
    up_to_date: bool = Field(description="There is nothing to write. Generating gets 409.")
    max_calls: int = Field(description="The run pauses here.")
    max_tokens: int
    channel_note: str = Field(
        description="Channels of the brief that no text of this plan is for, and texts that are "
        "for no channel of it, in words. Empty if there are none."
    )
    provider: str
    simulated: bool
    data_use_notice: str | None


class FieldRuleInfo(BaseModel):
    """What one field accepts."""

    type: Literal["text", "number", "list"]
    required: bool = Field(description="A text that may not be blank.")
    min: int | None = Field(description="The smallest number, or the fewest items of a list.")
    max: int | None = Field(
        description="The most characters of a text, the largest number, or the most items."
    )
    recommended: int | None = Field(
        description="A longer text is allowed, but cut off where people read it."
    )
    choices: list[str] = Field(description="The only values, if there are any.")
    pattern: str | None = Field(description="A regular expression that the text matches.")


class CaseLimitInfo(BaseModel):
    """A length that replaces the one of the field."""

    max: int | None
    recommended: int | None
    per: Literal["text", "paragraph"] = Field(
        description="`paragraph`: for each part between blank lines, as in a thread of posts."
    )


class CaseInfo(BaseModel):
    """Lengths that hold while another field of the same item has a certain value."""

    field: str = Field(description="The field that decides, e.g. `variants[].platform`.")
    names: list[str] = Field(description="How to name this value to people.")
    equals: list[str] = Field(description="Lower-case values that are this case.")
    contains: list[str] = Field(description="So is a value with one of these in it.")
    limits: dict[str, CaseLimitInfo] = Field(description="By path, as in `fields`.")


class LimitsInfo(BaseModel):
    """What the server accepts, read from the contract of the text."""

    fields: dict[str, FieldRuleInfo] = Field(
        description="By path. `[]` is every item of a list: `emails[].subject`."
    )
    cases: list[CaseInfo] = Field(description="The first case that matches a value counts.")


class VersionInfo(BaseModel):
    number: int
    origin: VersionOrigin
    restored_from: int | None
    note: str
    simulated: bool
    model: str | None = Field(description="The model that wrote it. Empty for an edit.")
    created_at: datetime
    saved_by: str | None = Field(
        description="The name of the member who saved it. Empty if a run made it."
    )


class ProblemInfo(BaseModel):
    path: str = Field(description="The field in `data`. Empty: the text as a whole.")
    message: str


class NoteInfo(BaseModel):
    source: NoteSource = Field(
        description="Which check wrote it. `claim`: a risky phrase. `exclusion`: words that the "
        "brief excludes. `language`: a field in another language than the brief asked for. "
        "`figure`: a figure that neither the brief nor the fact sheet has. `old_value`: a fact "
        'has a newer value. `property`: an absolute property, such as "leak-proof", that neither '
        "the brief nor the fact sheet has. `placeholder`: a gap that nobody filled in. "
        "`brand`: a banned term. `repeat`: an email, ad, post, benefit, answer or bullet that "
        "says the same as an earlier one."
    )
    path: str = Field(description="The field in `data`, e.g. `emails.1.body`.")
    quote: str = Field(description="The words it is about, as they are in the field.")
    message: str
    can_accept: bool = Field(description="You can mark these words as right, with `accepted`.")


class AcceptedInfo(BaseModel):
    """Words that a person marked as right, so there is no note on them."""

    id: str
    quote: str
    everywhere: bool = Field(description="In every text of the campaign: a merge field.")


class WordRulesInfo(BaseModel):
    """The word rules that read this text for risky phrases."""

    language: str = Field(description="A language tag, e.g. `it`.")
    name: str
    state: RuleState = Field(
        description="`on`: they ran. `off`: they are written, but nobody who speaks the language "
        "has read them yet. `none`: there are none for this language."
    )
    message: str = Field(description="What the notes do not say. Empty when they are complete.")


class KeyMessageInfo(BaseModel):
    text: str
    places: list[str] = Field(
        description="The fields in `data` that have it word for word. Empty: not found like this."
    )


class CriticNoteInfo(BaseModel):
    """What the critic of the run said of a version before a person saw it."""

    passed: bool = Field(description="Its score reached the limit of the step.")
    score: float | None = Field(description="From 0 to 1. Empty if the run no longer says it.")
    threshold: float | None = Field(description="The limit of the step.")
    run_id: str | None = Field(
        description="With `step_id`: where the review is, /runs/{run_id}/steps/{step_id}."
    )
    step_id: str | None


class ContentDetail(BaseModel):
    id: str
    name: str
    title: str
    kind: str
    newest_version: int
    outdated: bool
    outdated_by: list[Setting] = Field(description="What has changed. Empty: not outdated.")
    review: ReviewStatus | None = Field(description="Of this version. Empty: needs no approval.")
    approved_at: datetime | None
    approved_by: str | None = Field(description="The name of the member, if it was one.")
    critic: CriticNoteInfo | None = Field(
        description="Of this version. Advice of a model; it blocks nothing. Empty: no critic "
        "judged it, e.g. a person wrote it."
    )
    version: VersionInfo
    data: dict[str, Any]
    html: str = Field(description="The text for reading. Markup in it was written by the server.")
    limits: LimitsInfo
    notes: list[NoteInfo] = Field(
        description="What to check before publishing. Advice from code; it blocks nothing."
    )
    language: str | None = Field(
        description="The language that the brief asked for. Empty when it named none."
    )
    word_rules: WordRulesInfo
    key_messages: list[KeyMessageInfo]
    platforms: list[str] = Field(
        description="Channels of the brief to offer for an ad or a post. Any other name is allowed."
    )
    accepted: list[AcceptedInfo]


class CheckInfo(BaseModel):
    """What code says about a text that is not saved."""

    notes: list[NoteInfo]
    key_messages: list[KeyMessageInfo]
    problems: list[ProblemInfo] = Field(description="Why it could not be saved. Empty: it could.")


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


def _change_info(change: TextChange | OptionRequest | None) -> ChangeInfo | None:
    if change is None:
        return None
    return ChangeInfo(
        content_id=change.item_id,
        part=change.part,
        instruction=change.instruction,
        options=change.count if isinstance(change, OptionRequest) else None,
    )


def run_info(state: RunState) -> RunInfo:
    record = state.record
    return RunInfo.model_validate(
        {
            "id": state.run.run_id,
            "change": _change_info(state.change),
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
            "texts": state.texts,
            "steps": [
                {
                    "id": s.step_id,
                    "name": state.step_names.get(s.step_id, s.step_id),
                    "status": s.status.value,
                    "detail": s.detail,
                    "error": s.error,
                    "taken_from": _reference(state.earlier.get(s.reused_from or "")),
                }
                for s in (record.steps.values() if record else ())
            ],
        }
    )


def _reference(run: EarlierRun | None) -> RunReference | None:
    return RunReference(id=run.id, started_at=run.started_at) if run else None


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
        dates=campaign.dates,
        duration_problem=duration_problem(
            campaign.brief.duration_weeks, campaign.dates.start, campaign.dates.end
        ),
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
                review=c.review_status,
                simulated=c.version.simulated,
                critic_passed=c.version.critic_passed,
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
            PlannedTextInfo.model_validate(d, from_attributes=True) for d in plan.deliverables
        ],
        expected_calls=plan.expected_calls,
        all_calls=plan.all_calls,
        up_to_date=plan.up_to_date,
        max_calls=plan.max_calls,
        max_tokens=plan.max_tokens,
        channel_note=plan.channel_note,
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
        saved_by=version.saved_by,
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
        review=content.review_status,
        approved_at=content.approval.approved_at if content.approval else None,
        approved_by=content.approval.approved_by if content.approval else None,
        critic=(
            CriticNoteInfo.model_validate(content.critic, from_attributes=True)
            if content.critic
            else None
        ),
        version=version_info(content.version),
        data=artifact.data,
        html=markdown_to_html(artifact_markdown(artifact)),
        limits=LimitsInfo.model_validate(limits_of(artifact), from_attributes=True),
        notes=[NoteInfo.model_validate(note, from_attributes=True) for note in content.notes()],
        language=artifact.language,
        word_rules=WordRulesInfo.model_validate(content.word_rules(), from_attributes=True),
        key_messages=[
            KeyMessageInfo.model_validate(message, from_attributes=True)
            for message in content.key_messages()
        ],
        platforms=content.platforms(),
        accepted=[
            AcceptedInfo(id=note.id, quote=note.quote, everywhere=note.item_id is None)
            for note in content.review.accepted_in(content.item)
        ],
    )


def check_info(check: TextCheck) -> CheckInfo:
    return CheckInfo.model_validate(check, from_attributes=True)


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
