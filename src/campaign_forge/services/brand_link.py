"""The one place where learning from edits meets the brands (ADR-067)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from ..domain.brand import MAX_TERMS, BrandProfile
from ..domain.campaign import Campaign
from ..domain.scope import Scope
from ..exceptions import InvalidEditError
from ..memory.base import MemoryStore


class BrandLink(Protocol):
    def profile(self, scope: Scope, brand_id: str) -> BrandProfile:
        """The brand as it is now. ``NotFoundError`` if the caller has no such brand."""
        ...

    def campaigns(self, scope: Scope, brand_id: str) -> Mapping[str, Campaign]:
        """The campaigns that are written for the brand, by their id."""
        ...

    def ban(self, scope: Scope, brand_id: str, term: str) -> None:
        """Add a banned term. ``InvalidEditError`` if the brand has no room for it."""
        ...


class StoredBrands:
    """The brands of the memory store, by their name."""

    def __init__(self, memory: MemoryStore) -> None:
        self._memory = memory

    def profile(self, scope: Scope, brand_id: str) -> BrandProfile:
        return self._memory.get_brand(scope, brand_id)

    def campaigns(self, scope: Scope, brand_id: str) -> Mapping[str, Campaign]:
        """None yet: a campaign does not name its brand."""
        return {}

    def ban(self, scope: Scope, brand_id: str, term: str) -> None:
        self._memory.save_brand(scope, with_banned(self.profile(scope, brand_id), term))


def with_banned(profile: BrandProfile, term: str) -> BrandProfile:
    """The brand with one more banned term."""
    if len(profile.banned_terms) >= MAX_TERMS:
        raise InvalidEditError(
            [f"term: This brand has {MAX_TERMS} banned words, which is the limit. Remove one."]
        )
    banned = [*profile.banned_terms, term]
    return BrandProfile.model_validate({**profile.model_dump(), "banned_terms": banned})
