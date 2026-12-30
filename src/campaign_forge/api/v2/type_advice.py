"""The endpoints for a suggested type of campaign (ADR-072)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.campaign import BriefDraft
from ...domain.scope import Scope
from ...services import Platform


class SuggestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief: BriefDraft = Field(description="Complete, as for a plan.")


class LeftOutStepInfo(BaseModel):
    id: str = Field(description="For `skip_steps` of the campaign.")
    name: str


class TypeSuggestionInfo(BaseModel):
    """A suggested type. It changes nothing: send it with a campaign to use it."""

    id: str
    running: bool
    workflow: str | None = Field(
        description="A type from /campaign-types. Null: there is no suggestion, and `problem` "
        "says why."
    )
    leave_out: list[LeftOutStepInfo] = Field(
        description="Optional steps of this type that the brief does not need."
    )
    reason: str = Field(description="In the words of the model. Empty if it gave none.")
    problem: str | None
    retry_after: float | None = Field(description="Seconds the provider asked to wait.")
    simulated: bool = Field(
        description="The offline demo answered. It does not read the brief, so it never suggests."
    )


def add_routes(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    advice = platform.type_advice
    path = "/campaign-types/suggestions"

    @router.post(
        path,
        response_model=TypeSuggestionInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["campaigns"],
    )
    def suggest_type(
        body: SuggestionRequest, scope: Scope = Depends(run_starter)
    ) -> TypeSuggestionInfo:
        """Let a model suggest a type for a brief. Poll until `running` is false.

        Usually one model call, and a second one if the first answer cannot be read.
        """
        return _info(advice.start(scope, body.brief))

    @router.get(f"{path}/{{suggestion_id}}", response_model=TypeSuggestionInfo, tags=["campaigns"])
    def get_type_suggestion(
        suggestion_id: str, scope: Scope = Depends(caller)
    ) -> TypeSuggestionInfo:
        """The suggestion, as soon as `running` is false."""
        return _info(advice.get(scope, suggestion_id))


def _info(suggestion: object) -> TypeSuggestionInfo:
    return TypeSuggestionInfo.model_validate(suggestion, from_attributes=True)
