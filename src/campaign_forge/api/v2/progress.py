"""How far a campaign's run is, for a page that asks again and again (ADR-052)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends

from ...domain.scope import Scope
from ...services import Platform
from .models import RunInfo, run_info


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    @router.get("/campaigns/{campaign_id}/run", response_model=RunInfo, tags=["campaigns"])
    def get_run(campaign_id: str, scope: Scope = Depends(caller)) -> RunInfo:
        """The last run, without the brief and the texts: the light way to follow it.

        Ask every 2 seconds while `running` is true. When `texts` has grown or the run has
        stopped, read the campaign again. Every answer is the whole state, so an answer that got
        lost needs no repair.
        """
        return run_info(platform.campaigns.current_run(scope, campaign_id))
