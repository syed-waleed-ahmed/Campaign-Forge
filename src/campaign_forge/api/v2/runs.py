"""``/api/v2/runs``: every run of the caller, step by step, and what a person decides about it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.provenance import Basis
from ...domain.scope import Scope
from ...exports import markdown_to_html
from ...orchestration.state import StepStatus
from ...services import Platform
from ...services.findings import Findings, readable, web_address
from ...services.limits import limits_of
from ...services.run_views import RunLine, RunReport, StepDetail, StepReport
from .models import LimitsInfo, RunStatusName
from .paging import cursor_of, position_of

#: What the list can be filtered by. The rest is over in a moment.
RunFilter = Literal[
    "running", "waiting_for_approval", "paused", "interrupted", "failed", "completed", "cancelled"
]


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #
class _Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str = Field(default="", max_length=500)


class ApproveRequest(_Decision):
    data: dict[str, Any] | None = Field(
        default=None, description="Every field of the result as changed by you, or nothing."
    )


class RejectRequest(_Decision):
    pass


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #
class CampaignRef(BaseModel):
    id: str
    name: str


class RunListItem(BaseModel):
    id: str
    workflow: str
    status: RunStatusName = Field(
        description="`interrupted`: the program that executed it has stopped. It can be resumed."
    )
    reason: str | None
    campaign: CampaignRef | None
    steps_total: int
    steps_done: int
    steps_failed: int
    steps_skipped: int = Field(description="Not needed, or without the result of a failed one.")
    llm_calls: int
    total_tokens: int
    usage_complete: bool
    created_at: datetime
    updated_at: datetime


class RunList(BaseModel):
    runs: list[RunListItem]
    total: int = Field(description="Runs with the wanted status, on this page or not.")
    unreadable: list[str] = Field(description="Stored runs that cannot be read. In no list.")
    next: str | None = Field(description="Send it as `cursor` for the next page.")


class TextRef(BaseModel):
    """The version of a campaign text that a result became."""

    id: str
    version: int


class EarlierRunInfo(BaseModel):
    id: str
    started_at: datetime | None = Field(description="Empty if the campaign was forgotten.")


class StepResultInfo(BaseModel):
    title: str
    kind: str
    text: TextRef | None


class RunStepInfo(BaseModel):
    id: str
    name: str
    status: str
    optional: bool
    attempts: int
    seconds: float | None = Field(description="Of the last attempt.")
    models: list[str] = Field(description="`provider/model` of its calls.")
    calls: int
    input_tokens: int
    output_tokens: int
    usage_complete: bool
    retries: int = Field(description="Requests repeated because the provider did not answer.")
    fallback_from: str | None = Field(description="The provider that could not answer.")
    detail: str | None
    error: str | None
    error_type: str | None
    notes: list[str]
    review_score: float | None
    revisions: int
    taken_from: EarlierRunInfo | None = Field(
        description="The earlier run that did this step. This one spent nothing on it, so "
        "`attempts` and `calls` are 0, and the review is of that run."
    )
    edited: bool = Field(description="Taken over as a person had changed it.")
    result: StepResultInfo | None


class RunLimits(BaseModel):
    max_llm_calls: int
    max_total_tokens: int
    max_wall_seconds: float


class RunDetail(BaseModel):
    id: str
    workflow: str | None = Field(description="Empty until the first checkpoint of the run.")
    status: RunStatusName
    running: bool
    elsewhere: bool = Field(
        description="Another program on the same data executes it, a second server or the "
        "command line: stop it there."
    )
    pausing: bool = Field(description="It stops after the steps that are running.")
    reason: str | None
    error: str | None
    resume_after: float | None = Field(description="Seconds the provider asked to wait.")
    can_resume: bool
    can_pause: bool
    can_cancel: bool
    can_decide: bool = Field(description="A step waits, and no other step is running.")
    can_delete: bool = Field(
        description="It belongs to no campaign and is not executing. The record of a "
        "campaign's run goes when the campaign is deleted."
    )
    simulated: bool
    campaign: CampaignRef | None
    created_at: datetime | None
    updated_at: datetime | None
    llm_calls: int
    input_tokens: int
    output_tokens: int
    usage_complete: bool
    limits: RunLimits | None = Field(description="Of one execution. Resuming starts a new one.")
    events_cut: bool = Field(description="The numbers of the first steps are too low.")
    steps: list[RunStepInfo]


class ClaimInfo(BaseModel):
    statement: str
    basis: Basis
    verdict: str | None = Field(description="What the fact check of the run says, if it has one.")
    note: str
    source_ids: list[str]


class SourceInfo(BaseModel):
    id: str
    title: str
    source: str
    url: str | None = Field(description="The address, if it is a page on the web.")
    excerpt: str
    retrieved_at: datetime


class FindingsInfo(BaseModel):
    claims: list[ClaimInfo]
    sources: list[SourceInfo]


class CallInfo(BaseModel):
    agent: str
    provider: str
    model: str
    at: datetime
    seconds: float = Field(description="With its retries.")
    input_tokens: int
    output_tokens: int
    usage_complete: bool
    retries: int


class RunStepDetail(FindingsInfo):
    run_id: str
    run_status: RunStatusName
    workflow: str
    campaign: CampaignRef | None
    simulated: bool
    can_decide: bool
    step: RunStepInfo
    data: dict[str, Any]
    html: str = Field(description="The result for reading. Markup in it was written by the server.")
    language: str | None = Field(
        description="The language that the brief asked for, of a text that people will read."
    )
    review_html: str | None
    limits: LimitsInfo | None = Field(
        description="What an edit may write, while the step can be decided."
    )
    calls: list[CallInfo]


# --------------------------------------------------------------------------- #
# Mapping
# --------------------------------------------------------------------------- #
def _line(line: RunLine) -> RunListItem:
    run = line.summary
    return RunListItem.model_validate(
        {
            "id": run.run_id,
            "workflow": run.workflow_name,
            "status": line.status,
            "reason": run.status_reason,
            "campaign": line.campaign and {"id": line.campaign.id, "name": line.campaign.name},
            "steps_total": len(run.steps),
            "steps_done": line.steps(StepStatus.SUCCEEDED),
            "steps_failed": line.steps(StepStatus.FAILED),
            "steps_skipped": line.steps(StepStatus.SKIPPED),
            "llm_calls": run.llm_calls,
            "total_tokens": run.usage.total_tokens,
            "usage_complete": run.usage.complete,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }
    )


def _step(step: StepReport) -> RunStepInfo:
    state, usage = step.state, step.usage
    result = None
    if step.result is not None and step.title is not None:
        text = TextRef(id=step.text.item_id, version=step.text.number) if step.text else None
        result = StepResultInfo(title=step.title, kind=step.result.kind, text=text)
    return RunStepInfo(
        id=state.step_id,
        name=step.name,
        status=step.status,
        optional=step.optional,
        attempts=state.attempts,
        seconds=step.seconds,
        models=step.models,
        calls=len(step.calls),
        input_tokens=usage.prompt_tokens,
        output_tokens=usage.completion_tokens,
        usage_complete=usage.complete,
        retries=step.retries,
        fallback_from=step.fallback_from,
        detail=state.detail,
        error=state.error,
        error_type=state.error_type,
        notes=list(state.notes),
        review_score=state.review_score,
        revisions=state.revisions,
        taken_from=step.taken_from
        and EarlierRunInfo(id=step.taken_from.run_id, started_at=step.taken_from.started_at),
        edited=state.generated_id is not None,
        result=result,
    )


def _campaign(report: RunReport) -> CampaignRef | None:
    link = report.campaign
    return CampaignRef(id=link.id, name=link.name) if link else None


def _run(report: RunReport) -> RunDetail:
    record = report.record
    return RunDetail.model_validate(
        {
            "id": report.run_id,
            "workflow": record.definition.name if record else None,
            "status": report.status,
            "running": report.running,
            "elsewhere": report.elsewhere,
            "pausing": report.pausing,
            # While it executes, the last checkpoint can still say why it stopped before.
            "reason": record.status_reason if record and not report.running else None,
            "error": report.error,
            "resume_after": record.resume_after if record else None,
            "can_resume": report.can_resume,
            "can_pause": report.can_pause,
            "can_cancel": report.can_cancel,
            "can_decide": report.can_decide,
            "can_delete": report.can_delete,
            "simulated": report.simulated,
            "campaign": _campaign(report),
            "created_at": record.created_at if record else None,
            "updated_at": record.updated_at if record else None,
            "llm_calls": record.llm_calls if record else 0,
            "input_tokens": record.usage.prompt_tokens if record else 0,
            "output_tokens": record.usage.completion_tokens if record else 0,
            "usage_complete": record.usage.complete if record else True,
            "limits": record.limits.model_dump() if record else None,
            "events_cut": report.events_cut,
            "steps": [_step(step) for step in report.steps],
        }
    )


def findings_info(found: Findings) -> dict[str, Any]:
    """The fields of :class:`FindingsInfo`."""
    return {
        "claims": [
            {
                "statement": claim.statement,
                "basis": claim.basis,
                "verdict": claim.verdict,
                "note": claim.note,
                "source_ids": claim.evidence_ids,
            }
            for claim in found.claims
        ],
        "sources": [
            {
                "id": source.id,
                "title": source.title,
                "source": source.source,
                "url": web_address(source.source),
                "excerpt": source.excerpt,
                "retrieved_at": source.retrieved_at,
            }
            for source in found.sources
        ],
    }


def _step_detail(detail: StepDetail) -> RunStepDetail:
    run, step = detail.run, detail.step
    assert run.record is not None and step.result is not None  # or there is no detail
    return RunStepDetail.model_validate(
        {
            "run_id": run.run_id,
            "run_status": run.status,
            "workflow": run.record.definition.name,
            "campaign": _campaign(run),
            "simulated": run.simulated,
            "can_decide": run.can_decide and step.waiting,
            "step": _step(step),
            "data": step.result.data,
            "html": markdown_to_html(readable(step.result)),
            "language": step.result.language,
            "review_html": (markdown_to_html(readable(detail.review)) if detail.review else None),
            "limits": (asdict(limits_of(step.result)) if run.can_decide and step.waiting else None),
            "calls": [
                {
                    "agent": call.agent,
                    "provider": call.provider,
                    "model": call.model,
                    "at": call.at,
                    "seconds": call.seconds,
                    "input_tokens": call.usage.prompt_tokens,
                    "output_tokens": call.usage.completion_tokens,
                    "usage_complete": call.usage.complete,
                    "retries": call.retries,
                }
                for call in step.calls
            ],
            **findings_info(detail.findings),
        }
    )


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
def add_run_routes(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    views = platform.run_views
    run_path = "/runs/{run_id}"
    step_path = f"{run_path}/steps/{{step_id}}"

    def detail(scope: Scope, run_id: str) -> RunDetail:
        return _run(views.report(scope, run_id))

    @router.get("/runs", response_model=RunList, tags=["runs"])
    def list_runs(
        status: RunFilter | None = Query(default=None, description="Default: all."),
        limit: int = Query(default=50, ge=1, le=100),
        cursor: str | None = Query(default=None, max_length=200, description="From `next`."),
        scope: Scope = Depends(caller),
    ) -> RunList:
        """Your runs, newest first, also those that a campaign, a script or the CLI started."""
        page = views.page(scope, limit=limit, status=status, after=position_of(cursor))
        return RunList(
            runs=[_line(line) for line in page.lines],
            total=page.total,
            unreadable=list(page.unreadable),
            next=cursor_of(page.next) if page.next else None,
        )

    @router.get(run_path, response_model=RunDetail, tags=["runs"])
    def get_run(run_id: str, scope: Scope = Depends(caller)) -> RunDetail:
        """A run with the time, the calls and the tokens of each step, without the results."""
        return detail(scope, run_id)

    @router.get(step_path, response_model=RunStepDetail, tags=["runs"])
    def get_step(run_id: str, step_id: str, scope: Scope = Depends(caller)) -> RunStepDetail:
        """The result of a step with its claims, their sources, its review and its calls."""
        return _step_detail(views.step(scope, run_id, step_id))

    @router.post(
        f"{step_path}/approve",
        response_model=RunDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["runs"],
    )
    def approve(
        run_id: str, step_id: str, body: ApproveRequest, scope: Scope = Depends(run_starter)
    ) -> RunDetail:
        """Approve a waiting step, with your changes if you send `data`. The run goes on.

        Changes that break the contract of the result are refused with 422 `invalid_edit`,
        and the run keeps waiting.
        """
        platform.approve(
            scope, run_id, step_id, approved=True, comment=body.comment, edited_data=body.data
        )
        return detail(scope, run_id)

    @router.post(f"{step_path}/reject", response_model=RunDetail, tags=["runs"])
    def reject(
        run_id: str, step_id: str, body: RejectRequest, scope: Scope = Depends(caller)
    ) -> RunDetail:
        """Reject a waiting step. That cancels the run; its finished results stay."""
        platform.approve(scope, run_id, step_id, approved=False, comment=body.comment)
        return detail(scope, run_id)

    @router.post(
        f"{run_path}/resume",
        response_model=RunDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["runs"],
    )
    def resume(run_id: str, scope: Scope = Depends(run_starter)) -> RunDetail:
        """Continue a paused, failed or interrupted run. Finished steps are not repeated."""
        platform.resume(scope, run_id)
        return detail(scope, run_id)

    @router.post(
        f"{run_path}/pause",
        response_model=RunDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["runs"],
    )
    def pause(run_id: str, scope: Scope = Depends(caller)) -> RunDetail:
        """Stop a run after the steps that are running, so that it can be resumed later."""
        platform.pause(scope, run_id)
        return detail(scope, run_id)

    @router.post(f"{run_path}/cancel", response_model=RunDetail, tags=["runs"])
    def cancel(run_id: str, scope: Scope = Depends(caller)) -> RunDetail:
        """End a run for good at its next safe point. Its finished results stay."""
        platform.cancel(scope, run_id)
        return detail(scope, run_id)

    @router.delete(run_path, status_code=status.HTTP_204_NO_CONTENT, tags=["runs"])
    def delete(run_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete the record of a run for good, with its results and its numbers.

        Only for a run that belongs to no campaign, such as a suggested type, a drafted brand
        or a run of the command line, and not while it is executing (409). The record of a
        campaign's run goes when the campaign is deleted.
        """
        platform.delete_run(scope, run_id)
