"""The endpoints of the fact sheet, and of notes that a person marks as right (ADR-048)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.facts import FactDraft, FactKind, FactLabel, FactSource, FactValue
from ...domain.scope import Scope
from ...services import Platform
from ...services.facts import FactLine, FactsView
from .models import CampaignDetail, ContentDetail, campaign_detail, content_detail


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FactCreate(_Request):
    label: FactLabel
    kind: FactKind
    value: FactValue = Field(
        description="With its currency, % or unit: `29 EUR`, `20%`, `4.8/5`, `1 March 2027`, "
        "`48,000 riders`. A `claim` is a sentence."
    )
    source: FactSource = Field(default="", description="Where it comes from, in your words.")
    replaces: FactValue | None = Field(
        default=None, description="A value the texts may still have, to be found and replaced."
    )


class FactUpdate(_Request):
    """The whole fact as it should be."""

    revision: int = Field(ge=1, description="The revision you read. An older one gets 409.")
    label: FactLabel
    kind: FactKind
    value: FactValue
    source: FactSource = ""


class ReplaceRequest(_Request):
    revision: int = Field(ge=1, description="The revision of the fact you read.")
    content_id: str
    base_version: int = Field(ge=1, description="The version you read. An older one gets 409.")


class ReplaceInBriefRequest(_Request):
    revision: int = Field(ge=1, description="The revision of the fact you read.")
    campaign_revision: int = Field(
        ge=1, description="The `revision` in `old_brief`. An older one gets 409."
    )


class AcceptRequest(_Request):
    quote: str = Field(
        min_length=1, max_length=200, description="The words of the note, exactly as they are."
    )


class OldValueInfo(BaseModel):
    path: str = Field(description="The field in `data` or in the brief, e.g. `emails.1.body`.")
    before: str = Field(description="The text in front of it, shortened.")
    quote: str
    after: str
    replacement: str | None = Field(
        description="The new value in the notation of the text. Empty: change it by hand."
    )


class OldTextInfo(BaseModel):
    content_id: str
    title: str
    version: int
    places: list[OldValueInfo]


class OldBriefInfo(BaseModel):
    revision: int = Field(description="The revision of the campaign that this was read from.")
    places: list[OldValueInfo]


class FactInfo(BaseModel):
    id: str
    label: str
    kind: FactKind
    value: str
    source: str
    former: list[str] = Field(description="The values it had before, newest first.")
    revision: int
    updated_at: datetime
    old_texts: list[OldTextInfo] = Field(
        description="Texts whose newest version still has an older value."
    )
    old_brief: OldBriefInfo | None = Field(
        description="The brief, if it still has an older value. A new run would bring it back."
    )


class GivenInfo(BaseModel):
    """A figure that the campaign has anyway, read by code. It backs the texts like a fact.
    What a fact says as well is not repeated here."""

    source: Literal["brief", "dates"]
    field: str = Field(description="The field of the brief, or `start` or `end`.")
    kind: FactKind
    value: str
    replaced_by: str | None = Field(description="The id of the fact that has a newer value.")


class FactSheetInfo(BaseModel):
    facts: list[FactInfo]
    given: list[GivenInfo]


def _fact_info(line: FactLine) -> FactInfo:
    fact = line.fact
    return FactInfo(
        id=fact.id,
        label=fact.label,
        kind=fact.kind,
        value=fact.value,
        source=fact.source,
        former=list(fact.former),
        revision=fact.revision,
        updated_at=fact.updated_at,
        old_texts=[
            OldTextInfo(
                content_id=text.item_id,
                title=text.title,
                version=text.version,
                places=[
                    OldValueInfo.model_validate(place, from_attributes=True)
                    for place in text.places
                ],
            )
            for text in line.old
        ],
        old_brief=line.brief and OldBriefInfo.model_validate(line.brief, from_attributes=True),
    )


def _sheet_info(view: FactsView) -> FactSheetInfo:
    return FactSheetInfo(
        facts=[_fact_info(line) for line in view.lines],
        given=[
            GivenInfo.model_validate(
                {
                    "source": given.known.origin,
                    "field": given.known.label,
                    "kind": given.known.figure.kind,
                    "value": given.known.figure.quote,
                    "replaced_by": given.replaced_by.id if given.replaced_by else None,
                }
            )
            for given in view.given
        ],
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    facts = platform.facts
    path = "/campaigns/{campaign_id}/facts"
    content_path = "/campaigns/{campaign_id}/content/{content_id}"

    @router.get(path, response_model=FactSheetInfo, tags=["facts"])
    def get_facts(campaign_id: str, scope: Scope = Depends(caller)) -> FactSheetInfo:
        """What the texts may state: your facts, the figures in the brief and the dates.

        With each fact come the texts that still have an older value of it, and the brief.
        """
        return _sheet_info(facts.view(scope, campaign_id))

    @router.post(
        path, response_model=FactSheetInfo, status_code=status.HTTP_201_CREATED, tags=["facts"]
    )
    def add_fact(
        campaign_id: str, body: FactCreate, scope: Scope = Depends(caller)
    ) -> FactSheetInfo:
        """Add a fact. A value that cannot be read as its kind gets 422 `invalid_edit`."""
        draft = FactDraft(**body.model_dump(exclude={"replaces"}))
        facts.add(scope, campaign_id, draft, replaces=body.replaces)
        return _sheet_info(facts.view(scope, campaign_id))

    @router.put(f"{path}/{{fact_id}}", response_model=FactSheetInfo, tags=["facts"])
    def update_fact(
        campaign_id: str, fact_id: str, body: FactUpdate, scope: Scope = Depends(caller)
    ) -> FactSheetInfo:
        """Change a fact. Texts that have the old value are then in `old_texts`; none of
        them changes by itself."""
        draft = FactDraft(**body.model_dump(exclude={"revision"}))
        facts.update(scope, campaign_id, fact_id, draft, revision=body.revision)
        return _sheet_info(facts.view(scope, campaign_id))

    @router.delete(f"{path}/{{fact_id}}", response_model=FactSheetInfo, tags=["facts"])
    def remove_fact(
        campaign_id: str,
        fact_id: str,
        revision: int = Query(ge=1, description="The revision you read."),
        scope: Scope = Depends(caller),
    ) -> FactSheetInfo:
        """Remove a fact. Texts that state it are noted from then on."""
        facts.remove(scope, campaign_id, fact_id, revision=revision)
        return _sheet_info(facts.view(scope, campaign_id))

    @router.post(
        f"{path}/{{fact_id}}/replace",
        response_model=ContentDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["facts"],
    )
    def replace_old_value(
        campaign_id: str, fact_id: str, body: ReplaceRequest, scope: Scope = Depends(caller)
    ) -> ContentDetail:
        """Put the value of a fact in place of its older ones in one text.

        This is a new version of the text. No model is called. If the fact or the text
        changed since you read it, nothing is saved (409).
        """
        return content_detail(
            facts.replace(
                scope,
                campaign_id,
                fact_id,
                revision=body.revision,
                item_id=body.content_id,
                base=body.base_version,
            )
        )

    @router.post(
        f"{path}/{{fact_id}}/replace-in-brief", response_model=CampaignDetail, tags=["facts"]
    )
    def replace_old_value_in_brief(
        campaign_id: str,
        fact_id: str,
        body: ReplaceInBriefRequest,
        scope: Scope = Depends(caller),
    ) -> CampaignDetail:
        """Put the value of a fact in place of its older ones in the brief.

        Texts that were written from the brief before are then `outdated`, until you approve
        them again. If the fact or the campaign changed since you read it, nothing is saved
        (409).
        """
        facts.replace_in_brief(
            scope,
            campaign_id,
            fact_id,
            revision=body.revision,
            campaign_revision=body.campaign_revision,
        )
        return campaign_detail(platform.campaigns.view(scope, campaign_id))

    @router.post(
        f"{content_path}/accepted",
        response_model=ContentDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["content"],
    )
    def accept(
        campaign_id: str, content_id: str, body: AcceptRequest, scope: Scope = Depends(caller)
    ) -> ContentDetail:
        """Mark the words of a note as right, if its `can_accept` says so.

        A figure is then right in this text. A field in brackets, such as `{first_name}`, is
        right in every text of the campaign.
        """
        return content_detail(facts.accept(scope, campaign_id, content_id, body.quote))

    @router.delete(
        f"{content_path}/accepted/{{accepted_id}}", response_model=ContentDetail, tags=["content"]
    )
    def undo_accept(
        campaign_id: str, content_id: str, accepted_id: str, scope: Scope = Depends(caller)
    ) -> ContentDetail:
        """Take such a mark back."""
        return content_detail(facts.undo(scope, campaign_id, content_id, accepted_id))
