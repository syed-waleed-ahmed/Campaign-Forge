"""The endpoints for brand profiles (ADR-055)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.brand import BrandProfile
from ...domain.scope import Scope
from ...services import Platform
from ...services.brand_draft import BrandDraft
from ...services.brands import BrandEntry
from ..browser import V2_PREFIX


class BrandInfo(BaseModel):
    id: str = Field(description="Stays the same when the brand is renamed.")
    version: str = Field(description="Send it as `base` with a change. Any change replaces it.")
    profile: BrandProfile
    campaigns: int = Field(description="How many campaigns use it.")
    updated_at: datetime


class BrandUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: str = Field(max_length=64, description="The `version` you edited. An older one gets 409.")
    profile: BrandProfile = Field(description="The whole profile, as changed by you.")


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2000, description="A public page of the brand.")


class BrandDraftInfo(BaseModel):
    """A suggested profile. It is not stored as a brand: send it to `POST /brands` for that."""

    id: str
    running: bool
    profile: BrandProfile | None
    source: str | None = Field(description="The page that was read, after its redirects.")
    cut: str = Field(description="How much of a long page was used.")
    problem: str | None
    simulated: bool = Field(description="The offline demo wrote it and read no page.")


def add_routes(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    brands = platform.brands
    drafts = platform.brand_drafts

    @router.get("/brands", response_model=list[BrandInfo], tags=["brands"])
    def list_brands(scope: Scope = Depends(caller)) -> list[BrandInfo]:
        """Your brand profiles, by name. The command line and the Streamlit app use the same."""
        return [brand_info(entry) for entry in brands.all(scope)]

    @router.post(
        "/brands", response_model=BrandInfo, status_code=status.HTTP_201_CREATED, tags=["brands"]
    )
    def create_brand(
        body: BrandProfile, response: Response, scope: Scope = Depends(caller)
    ) -> BrandInfo:
        """Save a new brand. If there is one with this name, nothing is saved (409)."""
        entry = brands.create(scope, body)
        response.headers["Location"] = f"{V2_PREFIX}brands/{entry.brand.id}"
        return brand_info(entry)

    @router.get("/brands/{brand_id}", response_model=BrandInfo, tags=["brands"])
    def get_brand(brand_id: str, scope: Scope = Depends(caller)) -> BrandInfo:
        return brand_info(brands.get(scope, brand_id))

    @router.put("/brands/{brand_id}", response_model=BrandInfo, tags=["brands"])
    def update_brand(brand_id: str, body: BrandUpdate, scope: Scope = Depends(caller)) -> BrandInfo:
        """Replace a brand. Texts that follow the older one are then `outdated`."""
        return brand_info(brands.change(scope, brand_id, body.profile, base=body.base))

    @router.delete("/brands/{brand_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["brands"])
    def delete_brand(brand_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete a brand. A campaign that uses it needs another choice before it generates."""
        brands.delete(scope, brand_id)

    @router.post(
        "/brands/drafts",
        response_model=BrandDraftInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["brands"],
    )
    def draft_brand(body: DraftRequest, scope: Scope = Depends(run_starter)) -> BrandDraftInfo:
        """Read one page and let a model suggest a profile from it. It saves no brand.

        The page has to be public and allowed by its robots.txt (400 if not). One model call.
        """
        return draft_info(drafts.start(scope, body.url))

    @router.get("/brands/drafts/{draft_id}", response_model=BrandDraftInfo, tags=["brands"])
    def get_draft(draft_id: str, scope: Scope = Depends(caller)) -> BrandDraftInfo:
        """The suggestion, as soon as `running` is false."""
        return draft_info(drafts.get(scope, draft_id))


def brand_info(entry: BrandEntry) -> BrandInfo:
    brand = entry.brand
    return BrandInfo(
        id=brand.id,
        version=brand.profile.fingerprint(),
        profile=brand.profile,
        campaigns=entry.campaigns,
        updated_at=brand.updated_at,
    )


def draft_info(draft: BrandDraft) -> BrandDraftInfo:
    return BrandDraftInfo.model_validate(draft, from_attributes=True)
