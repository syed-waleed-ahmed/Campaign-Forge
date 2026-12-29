"""The endpoints for the brand check of a campaign (ADR-055)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from ...domain.scope import Scope
from ...services import Platform
from ...services.brand_check import EXPECTED_CALLS, BrandReport, Verdict
from .models import CampaignBrand


class RulePlaceInfo(BaseModel):
    content_id: str
    title: str
    path: str = Field(description="The field or the part. Empty: the whole text.")
    quote: str = Field(description="The banned words, as they are written there.")


class BrandRuleInfo(BaseModel):
    kind: Literal["banned_term", "disclaimer", "preferred_term"]
    rule: str = Field(description="The word or the sentence, as the brand has it.")
    where: str = Field(description="Which texts need a sentence, in words.")
    status: Literal["kept", "broken", "unused", "not_checked"] = Field(
        description="`unused`: a word to use that is in no text, which is no fault. "
        "`not_checked`: there is no text that the rule is about."
    )
    places: list[RulePlaceInfo] = Field(description="Where it is broken.")


class JudgedRuleInfo(BaseModel):
    kind: Literal["always", "never"]
    rule: str
    kept: bool | None = Field(description="Empty if no model has judged it.")
    reason: str


class BrandVerdict(BaseModel):
    rules: list[JudgedRuleInfo] = Field(description="The guidelines that the brand has now.")
    voice: int | None = Field(
        description="1 (another brand) to 5 (unmistakably this one). Empty if not judged."
    )
    notes: list[str]
    texts: list[str] = Field(description="The titles of the texts it is about.")
    checked_at: datetime
    simulated: bool = Field(description="The offline demo made it, and does not judge.")
    changed: list[str] = Field(description="Texts that are new or have changed since.")
    brand_changed: bool


class BrandCheckInfo(BaseModel):
    brand: CampaignBrand | None
    rules: list[BrandRuleInfo] = Field(
        description="What code decides, for the newest texts. It is computed for every request "
        "and costs no model call."
    )
    verdict: BrandVerdict | None = Field(description="What a model said last.")
    can_check: bool = Field(description="Whether there is a text to check.")
    running: bool = Field(description="A check that you started is executing.")
    problem: str | None = Field(description="Why the last check you started has no result.")
    expected_calls: int = Field(description="Model calls of a new check.")


def add_routes(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    checks = platform.brand_checks
    path = "/campaigns/{campaign_id}/brand-check"

    @router.get(path, response_model=BrandCheckInfo, tags=["brands"])
    def get_brand_check(campaign_id: str, scope: Scope = Depends(caller)) -> BrandCheckInfo:
        """Each rule of the brand, and whether the newest texts keep it."""
        return check_info(checks.report(scope, campaign_id))

    @router.post(
        path,
        response_model=BrandCheckInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["brands"],
    )
    def start_brand_check(campaign_id: str, scope: Scope = Depends(run_starter)) -> BrandCheckInfo:
        """Let a model judge the voice and the guidelines again. Poll until `running` is false."""
        checks.start(scope, campaign_id)
        return check_info(checks.report(scope, campaign_id))


def check_info(report: BrandReport) -> BrandCheckInfo:
    brand_id = report.campaign.brand_id
    return BrandCheckInfo(
        brand=CampaignBrand(id=brand_id, name=report.brand.profile.name if report.brand else None)
        if brand_id
        else None,
        rules=[
            BrandRuleInfo(
                kind=rule.kind,
                rule=rule.rule,
                where=rule.where,
                status=rule.status,
                places=[
                    RulePlaceInfo(
                        content_id=place.content.item.id,
                        title=place.content.title,
                        path=place.path,
                        quote=place.quote,
                    )
                    for place in rule.places
                ],
            )
            for rule in report.rules
        ],
        verdict=_verdict_info(report.verdict) if report.verdict else None,
        can_check=report.can_check,
        running=report.running,
        problem=report.problem,
        expected_calls=EXPECTED_CALLS,
    )


def _verdict_info(verdict: Verdict) -> BrandVerdict:
    return BrandVerdict(
        rules=[JudgedRuleInfo.model_validate(r, from_attributes=True) for r in verdict.rules],
        voice=verdict.voice,
        notes=list(verdict.notes),
        texts=list(verdict.texts),
        checked_at=verdict.checked_at,
        simulated=verdict.simulated,
        changed=list(verdict.changed),
        brand_changed=verdict.brand_changed,
    )
