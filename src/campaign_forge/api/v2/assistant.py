"""``/api/v2`` for the assistant of a campaign: ask, and apply what it proposes (ADR-062)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.assistant import (
    BriefProposal,
    FactProposal,
    GenerateProposal,
    Question,
    TurnState,
)
from ...domain.refine import ProposalState
from ...domain.scope import Scope
from ...services.assistant import AssistantService, Conversation, ProposalView, TurnView
from ...services.refine import EXPECTED_CALLS as REFINE_CALLS
from .models import CampaignDetail


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    about: str | None = Field(
        default=None, max_length=60, description="The id of the content that is open."
    )


class ApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(
        ge=1, description="The revision of the campaign you know. An older gets 409."
    )


class RefineProposalInfo(BaseModel):
    """Asking for a change of one text, as with `POST .../refine`."""

    kind: Literal["refine_text"]
    content_id: str
    title: str | None = Field(description="Null: the text is not there any more.")
    version: int
    part: str = Field(description="The place in `data`, e.g. `emails.1`. Empty: the whole text.")
    instruction: str


class ProposalInfo(BaseModel):
    """A change that the assistant suggests. Nothing happens until you apply it."""

    id: str
    state: ProposalState
    outdated: str | None = Field(description="Why it cannot be applied any more, if so.")
    change: Annotated[
        BriefProposal | FactProposal | RefineProposalInfo | GenerateProposal,
        Field(discriminator="kind"),
    ]
    expected_calls: int = Field(description="Model calls that applying it needs.")


class TurnInfo(BaseModel):
    """A question and its answer. Both are plain text."""

    id: str
    question: str
    asked_by: str | None = Field(description="The name of the member who asked, if it was one.")
    about: str | None = Field(description="The id of the content that was open.")
    state: TurnState
    answer: str
    error: str | None = Field(description="Why there is no answer.")
    retry_after: float | None = Field(description="Seconds the provider asked to wait.")
    refused: list[str] = Field(description="Proposals that were left out, and why.")
    unknown_numbers: list[str] = Field(
        description="Numbers in the answer that are not in the campaign's data."
    )
    proposals: list[ProposalInfo]
    model: str | None
    simulated: bool
    created_at: datetime


class AssistantInfo(BaseModel):
    """The conversation about a campaign, oldest message first."""

    turns: list[TurnInfo]
    older: int = Field(description="Messages before the first one here.")
    expected_calls: int = Field(description="Model calls for one answer.")


def assistant_info(conversation: Conversation) -> AssistantInfo:
    return AssistantInfo(
        turns=[_turn_info(view) for view in conversation.turns],
        older=conversation.older,
        expected_calls=conversation.expected_calls,
    )


def _turn_info(view: TurnView) -> TurnInfo:
    turn = view.turn
    return TurnInfo(
        **turn.model_dump(include=set(TurnInfo.model_fields)),
        proposals=[_proposal_info(proposal) for proposal in view.proposals],
    )


def _proposal_info(view: ProposalView) -> ProposalInfo:
    change = view.proposal.change
    info: BriefProposal | FactProposal | RefineProposalInfo | GenerateProposal
    if change.kind == "refine_text":
        calls = REFINE_CALLS
        info = RefineProposalInfo(
            kind=change.kind,
            content_id=change.item_id,
            title=view.title,
            version=change.version,
            part=change.part,
            instruction=change.instruction,
        )
    else:
        calls = change.expected_calls if change.kind == "generate_text" else 0
        info = change
    return ProposalInfo(
        id=view.proposal.id,
        state=view.proposal.state,
        outdated=view.outdated,
        change=info,
        expected_calls=calls,
    )


def add_assistant_routes(
    router: APIRouter,
    assistant: AssistantService,
    *,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
    detail: Callable[[Scope, str], CampaignDetail],
) -> None:
    path = "/campaigns/{campaign_id}/assistant"

    def conversation(scope: Scope, campaign_id: str) -> AssistantInfo:
        return assistant_info(assistant.conversation(scope, campaign_id))

    @router.get(path, response_model=AssistantInfo, tags=["assistant"])
    def get_assistant(campaign_id: str, scope: Scope = Depends(caller)) -> AssistantInfo:
        """The conversation. Poll it while the last message is `working`."""
        return conversation(scope, campaign_id)

    @router.delete(path, status_code=status.HTTP_204_NO_CONTENT, tags=["assistant"])
    def delete_assistant(campaign_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete the conversation. Changes that were applied stay."""
        assistant.clear(scope, campaign_id)

    @router.post(
        f"{path}/messages",
        response_model=AssistantInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["assistant"],
    )
    def ask(
        campaign_id: str, body: QuestionRequest, scope: Scope = Depends(run_starter)
    ) -> AssistantInfo:
        """Ask about the campaign, or for a change of it. The answer changes nothing itself."""
        assistant.ask(scope, campaign_id, body.question, about=body.about)
        return conversation(scope, campaign_id)

    @router.post(
        f"{path}/retry",
        response_model=AssistantInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["assistant"],
    )
    def ask_again(campaign_id: str, scope: Scope = Depends(run_starter)) -> AssistantInfo:
        """Ask the last question again. Only if it has no answer."""
        assistant.ask_again(scope, campaign_id)
        return conversation(scope, campaign_id)

    @router.post(f"{path}/stop", response_model=AssistantInfo, tags=["assistant"])
    def stop(campaign_id: str, scope: Scope = Depends(caller)) -> AssistantInfo:
        """Wait no longer for the answer."""
        assistant.stop(scope, campaign_id)
        return conversation(scope, campaign_id)

    @router.post(
        f"{path}/proposals/{{proposal_id}}/apply",
        response_model=CampaignDetail,
        tags=["assistant"],
    )
    def apply_proposal(
        campaign_id: str,
        proposal_id: str,
        body: ApplyRequest,
        scope: Scope = Depends(run_starter),
    ) -> CampaignDetail:
        """Carry out a proposal. It is checked again, and refused if what it was made for has
        changed. For a text it starts a run of the campaign."""
        assistant.apply(scope, campaign_id, proposal_id, revision=body.revision)
        return detail(scope, campaign_id)

    @router.post(
        f"{path}/proposals/{{proposal_id}}/dismiss",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["assistant"],
    )
    def dismiss_proposal(
        campaign_id: str, proposal_id: str, scope: Scope = Depends(caller)
    ) -> None:
        """Note that you do not want it."""
        assistant.dismiss(scope, campaign_id, proposal_id)
