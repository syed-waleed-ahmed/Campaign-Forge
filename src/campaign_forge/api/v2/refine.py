"""``/api/v2`` for one text: ask for a change of it, or for options to choose from (ADR-061)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.campaign import VersionOrigin
from ...domain.refine import MAX_INSTRUCTION, MAX_OPTIONS, Dropped, Instruction, PartPath
from ...domain.scope import Scope
from ...services.refine import OfferedOptions, Outcome, Refinable, RefineService
from .models import CampaignDetail, ContentDetail, FieldChangeInfo, content_detail


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1, description="The newest version you know. An older gets 409.")


class RefineRequest(_Request):
    part: PartPath = Field(
        default="", description="One of `parts`, e.g. `emails.1`. Empty: the whole text."
    )
    instruction: Instruction = Field(description="What to change, in your words.")


class OptionsRequest(_Request):
    part: PartPath = Field(min_length=1, description="One of `parts`, e.g. `emails.1.subject`.")
    instruction: str = Field(
        default="", max_length=MAX_INSTRUCTION, description="What the options should be like."
    )
    count: int = Field(default=3, ge=2, le=MAX_OPTIONS)


class PickRequest(_Request):
    option: int = Field(ge=0, description="The place of the option in `options`, from 0.")


class OptionsInfo(BaseModel):
    """What the model wrote and nobody has decided about yet."""

    id: str
    origin: VersionOrigin = Field(
        description="`variation`: options to choose from. `refined`: a change that was not added, "
        "because the text was edited while it was written."
    )
    version: int = Field(description="The version it was written from.")
    part: str
    instruction: str
    options: list[Any] = Field(description="Values for the part. For a whole text, all its data.")
    language: str | None = Field(
        description="The language tag of `options`. Null: the brief named none."
    )
    asked: int = Field(description="How many options the user asked for.")
    dropped: Dropped = Field(
        description="How many options code left out, by reason. The model may write more than "
        "`asked`, so there can be enough `options` all the same."
    )
    now: Any = Field(description="The part in the newest version. Null: it is not there any more.")
    changed: bool = Field(description="The part was changed after `version`.")
    changes: list[FieldChangeInfo] | None = Field(
        description="For `refined`: what taking it would change in the newest version."
    )
    simulated: bool
    created_at: datetime


class RefineInfo(BaseModel):
    """What can be asked for in a text."""

    refused: str | None = Field(description="Why nothing can be asked for, if so.")
    whole_refused: str | None = Field(description="Why only parts can be changed, if so.")
    parts: list[str] = Field(description="The places in `data` that can be changed alone.")
    expected_calls: int = Field(description="Model calls when nothing has to be repaired.")
    max_calls: int
    outcome: Outcome | None = Field(
        description="What the campaign's last run did, if it was for this text and is over: it "
        "wrote a `version`, its result is `waiting` in `offers`, or the text came back `unchanged`."
    )
    offers: list[OptionsInfo]


def refine_info(state: Refinable) -> RefineInfo:
    return RefineInfo(
        refused=state.refused,
        whole_refused=state.whole_refused,
        parts=list(state.parts),
        expected_calls=state.expected_calls,
        max_calls=state.max_calls,
        outcome=state.outcome,
        offers=[_options_info(offer) for offer in state.offers],
    )


def _options_info(offer: OfferedOptions) -> OptionsInfo:
    options = offer.options
    changes = offer.difference.changes if offer.difference is not None else None
    return OptionsInfo(
        id=options.id,
        origin=options.origin,
        version=options.version,
        part=options.part,
        instruction=options.instruction,
        options=options.options.options,
        language=options.artifact.language,
        asked=options.options.asked,
        dropped=options.options.dropped,
        now=offer.now,
        changed=offer.changed,
        changes=None
        if changes is None
        else [FieldChangeInfo.model_validate(change, from_attributes=True) for change in changes],
        simulated=options.simulated,
        created_at=options.created_at,
    )


def add_refine_routes(
    router: APIRouter,
    refine: RefineService,
    *,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
    detail: Callable[[Scope, str], CampaignDetail],
) -> None:
    path = "/campaigns/{campaign_id}/content/{content_id}"

    @router.get(f"{path}/refine", response_model=RefineInfo, tags=["content"])
    def get_refine(campaign_id: str, content_id: str, scope: Scope = Depends(caller)) -> RefineInfo:
        """What can be asked for in this text, and what waits for your decision."""
        return refine_info(refine.about(scope, campaign_id, content_id))

    @router.post(
        f"{path}/refine",
        response_model=CampaignDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["content"],
    )
    def start_refine(
        campaign_id: str,
        content_id: str,
        body: RefineRequest,
        scope: Scope = Depends(run_starter),
    ) -> CampaignDetail:
        """Change the text, or one part of it, as you say. The result is a new version.

        It is a run of the campaign: poll the campaign, and resume or cancel it there. If the
        text is edited while it runs, the result waits in `offers` for your decision.
        """
        refine.refine(
            scope,
            campaign_id,
            content_id,
            base=body.base_version,
            part=body.part,
            instruction=body.instruction,
        )
        return detail(scope, campaign_id)

    @router.post(
        f"{path}/options",
        response_model=CampaignDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["content"],
    )
    def start_options(
        campaign_id: str,
        content_id: str,
        body: OptionsRequest,
        scope: Scope = Depends(run_starter),
    ) -> CampaignDetail:
        """Write several options for one part. They wait in `offers` until you pick one."""
        refine.offer(
            scope,
            campaign_id,
            content_id,
            base=body.base_version,
            part=body.part,
            instruction=body.instruction,
            count=body.count,
        )
        return detail(scope, campaign_id)

    @router.post(
        f"{path}/options/{{options_id}}/pick",
        response_model=ContentDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["content"],
    )
    def pick_option(
        campaign_id: str,
        content_id: str,
        options_id: str,
        body: PickRequest,
        scope: Scope = Depends(caller),
    ) -> ContentDetail:
        """Put an option into the text, as a new version. The other options are gone then."""
        return content_detail(
            refine.pick(
                scope,
                campaign_id,
                content_id,
                options_id,
                option=body.option,
                base=body.base_version,
            )
        )

    @router.post(
        f"{path}/options/{{options_id}}/dismiss",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["content"],
    )
    def dismiss_options(
        campaign_id: str, content_id: str, options_id: str, scope: Scope = Depends(caller)
    ) -> None:
        """Drop the options. The text stays as it is."""
        refine.dismiss(scope, campaign_id, content_id, options_id)
