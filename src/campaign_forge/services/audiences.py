"""Saved audiences for people and for the campaigns that start from them (ADR-055)."""

from __future__ import annotations

from dataclasses import dataclass

from ..agents.schemas import AUDIENCE_KIND, AudienceResearch
from ..domain.audience import (
    MAX_PERSONAS,
    Audience,
    AudienceProfile,
    AudienceText,
    Author,
    Persona,
)
from ..domain.scope import Scope
from ..exceptions import ConflictError
from ..models import MAX_AUDIENCE_LEN
from ..storage import AudienceStore
from .campaigns import CampaignService


@dataclass(frozen=True)
class AudienceEntry:
    """An audience, and how many campaigns took their text from it."""

    audience: Audience
    campaigns: int


class AudienceService:
    def __init__(self, store: AudienceStore, campaigns: CampaignService) -> None:
        self._store = store
        self._campaigns = campaigns

    def all(self, scope: Scope) -> list[AudienceEntry]:
        """Every audience, by name."""
        uses = self._store.uses(scope)
        return [AudienceEntry(a, uses.get(a.id, 0)) for a in self._store.all(scope)]

    def get(self, scope: Scope, audience_id: str) -> AudienceEntry:
        return self._entry(scope, self._store.get(scope, audience_id))

    def create(
        self, scope: Scope, text: AudienceText, *, campaign_id: str | None = None
    ) -> AudienceEntry:
        """Store a new audience. ``campaign_id`` is the campaign it was drafted from: a
        persona that is still as it was suggested there keeps its author.

        Raises:
            ConflictError: if there is an audience with this name already.
        """
        suggested = self.draft(scope, campaign_id).personas if campaign_id else ()
        profile = AudienceProfile.signed(text, suggested)
        return self._entry(scope, self._store.create(scope, profile))

    def change(
        self, scope: Scope, audience_id: str, text: AudienceText, *, revision: int
    ) -> AudienceEntry:
        """Replace an audience. The campaigns that use it keep the text they took over.

        Raises:
            ConflictError: if it was changed since, or another audience has the new name.
        """
        known = self._store.get(scope, audience_id).profile.personas
        profile = AudienceProfile.signed(text, known)
        return self._entry(
            scope, self._store.change(scope, audience_id, profile, revision=revision)
        )

    def delete(self, scope: Scope, audience_id: str) -> None:
        self._store.delete(scope, audience_id)

    def draft(self, scope: Scope, campaign_id: str) -> AudienceProfile:
        """An audience from what a campaign has already: the text of its brief, and the
        personas that its last run found. No model is called and nothing is stored.

        Raises:
            ConflictError: if the brief says nothing about the audience.
        """
        view = self._campaigns.view(scope, campaign_id)
        description = view.campaign.brief.target_audience
        if not description:
            raise ConflictError("The brief of this campaign does not name an audience yet.")
        draft = AudienceProfile(name=view.campaign.name[:120], description=description)
        record = view.run.record if view.run else None
        found = [a for a in record.artifacts.values() if a.kind == AUDIENCE_KIND] if record else []
        if not found:
            return draft
        research = found[-1]
        by: Author = "demo" if research.produced_by.provider == "fake" else "model"
        for person in research.as_model(AudienceResearch).personas[:MAX_PERSONAS]:
            persona = Persona(name=person.name, description=person.description, by=by)
            longer = draft.model_copy(update={"personas": (*draft.personas, persona)})
            if len(longer.brief_text()) <= MAX_AUDIENCE_LEN:
                draft = longer
        return draft

    def _entry(self, scope: Scope, audience: Audience) -> AudienceEntry:
        return AudienceEntry(audience, self._store.uses(scope).get(audience.id, 0))
