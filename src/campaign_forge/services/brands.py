"""The stored brand profiles, for people and for the campaigns that use them (ADR-055).

They stay in the memory store, where the command line and the Streamlit app keep them too.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from ..domain.brand import MAX_TERMS, BrandProfile
from ..domain.campaign import Campaign
from ..domain.scope import Scope
from ..exceptions import ConflictError, EditProblem, InvalidEditError, MemoryNotFoundError
from ..memory.base import MemoryStore, StoredBrand
from ..storage import CampaignStore


@dataclass(frozen=True)
class BrandEntry:
    """A brand, and how many campaigns use it."""

    brand: StoredBrand
    campaigns: int


class BrandService:
    def __init__(self, memory: MemoryStore, campaigns: CampaignStore) -> None:
        self._memory = memory
        self._campaigns = campaigns

    def all(self, scope: Scope) -> list[BrandEntry]:
        """Every brand, by name."""
        uses = self._campaigns.brand_uses(scope)
        return [
            BrandEntry(brand, uses.get(brand.id, 0)) for brand in self._memory.stored_brands(scope)
        ]

    def get(self, scope: Scope, brand_id: str) -> BrandEntry:
        return self._entry(scope, self._memory.stored_brand(scope, brand_id))

    def create(self, scope: Scope, profile: BrandProfile) -> BrandEntry:
        """Store a new brand.

        Raises:
            ConflictError: if there is a brand with this name already.
        """
        return self._entry(scope, self._memory.create_brand(scope, profile))

    def change(
        self, scope: Scope, brand_id: str, profile: BrandProfile, *, base: str
    ) -> BrandEntry:
        """Replace a brand, also its name. ``base`` is the fingerprint of what was edited.

        Raises:
            ConflictError: if it was changed since, or another brand has the new name.
        """
        return self._entry(scope, self._memory.change_brand(scope, brand_id, profile, base=base))

    def ban_term(self, scope: Scope, brand_id: str, term: str) -> BrandEntry:
        """Add a word or phrase that the texts of a brand must not use.

        For every part of the program that adds one term and does not edit the whole brand.
        A term that is banned already changes nothing.

        Raises:
            InvalidEditError: if it is empty or too long, the list is full, or the brand wants
                this word to be used.
            ConflictError: if somebody else changed the brand at the same moment.
        """
        brand = self._memory.stored_brand(scope, brand_id)
        banned = brand.profile.banned_terms
        if term.strip().casefold() in {known.casefold() for known in banned}:
            return self._entry(scope, brand)
        if len(banned) >= MAX_TERMS:
            full = f"This brand has {MAX_TERMS} banned words, which is the limit. Remove one."
            raise InvalidEditError([EditProblem("banned_terms", full)])
        try:
            profile = BrandProfile.model_validate(
                {**brand.profile.model_dump(), "banned_terms": [*banned, term]}
            )
        except ValidationError as exc:
            message = exc.errors()[0]["msg"].removeprefix("Value error, ")
            raise InvalidEditError([EditProblem("banned_terms", message)]) from None
        return self.change(scope, brand_id, profile, base=brand.profile.fingerprint())

    def delete(self, scope: Scope, brand_id: str) -> None:
        """Delete a brand. The campaigns that use it say so, and need another choice."""
        self._memory.remove_brand(scope, brand_id)

    def _entry(self, scope: Scope, brand: StoredBrand) -> BrandEntry:
        return BrandEntry(brand, self._campaigns.brand_uses(scope).get(brand.id, 0))


def brand_digests(memory: MemoryStore, scope: Scope) -> dict[str, str]:
    """The fingerprint of every brand by its key, for ``Campaign.settings_digest``."""
    return {brand.id: brand.profile.fingerprint() for brand in memory.stored_brands(scope)}


def digests_of(brand: StoredBrand | None) -> dict[str, str]:
    """The same for one brand, or for none."""
    return {brand.id: brand.profile.fingerprint()} if brand else {}


def check_brand(campaign: Campaign, brand: StoredBrand | None) -> None:
    """
    Raises:
        ConflictError: if the campaign follows a brand that was deleted. A text would follow
            none then, without anybody having decided that.
    """
    if brand is None and campaign.brand_id is not None:
        raise ConflictError("The brand of this campaign was deleted. Choose another one, or none.")


def brand_of(memory: MemoryStore, scope: Scope, campaign: Campaign) -> StoredBrand | None:
    """The brand of a campaign as it is now. ``None`` if it has none, or if it was deleted."""
    if campaign.brand_id is None:
        return None
    try:
        return memory.stored_brand(scope, campaign.brand_id)
    except MemoryNotFoundError:
        return None
