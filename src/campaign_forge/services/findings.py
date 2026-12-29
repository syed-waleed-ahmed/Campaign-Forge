"""What a result says, on what basis, and where to read it.

An artifact keeps its claims and the evidence they cite. If the same run also checked its
facts, each claim gets that verdict too. Nothing here judges anything itself.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..agents.schemas import (
    AUDIENCE_KIND,
    BRAND_CHECK_KIND,
    COMPETITORS_KIND,
    FACT_CHECK_KIND,
    MARKET_KIND,
    POSITIONING_KIND,
    REPORT_KIND,
    SAFETY_KIND,
)
from ..agents.schemas.quality import FactCheck
from ..domain.artifacts import Artifact
from ..domain.provenance import Basis, Evidence
from ..domain.refine import OPTIONS_KIND
from ..domain.review import REVIEW_KIND
from ..exports import artifact_markdown
from .campaigns import TITLES

_REPORT_TITLES = {
    AUDIENCE_KIND: "Audience research",
    MARKET_KIND: "Market research",
    COMPETITORS_KIND: "Competitors",
    POSITIONING_KIND: "Positioning",
    FACT_CHECK_KIND: "Fact check",
    BRAND_CHECK_KIND: "Brand check",
    SAFETY_KIND: "Safety review",
    REVIEW_KIND: "Review",
    REPORT_KIND: "Campaign report",
    OPTIONS_KIND: "Options",
}


@dataclass(frozen=True)
class CheckedStatement:
    """A claim of a result. ``verdict`` is what a fact check of the same run said about it."""

    statement: str
    basis: Basis
    evidence_ids: tuple[str, ...]
    verdict: str | None = None
    note: str = ""


@dataclass(frozen=True)
class Findings:
    claims: tuple[CheckedStatement, ...]
    sources: tuple[Evidence, ...]


def title_of(kind: str) -> str:
    """The name of a kind of result for people. ``analytics.cro@1`` is "Analytics: cro"."""
    known = TITLES.get(kind) or _REPORT_TITLES.get(kind)
    if known:
        return known
    group, _, name = kind.partition("@")[0].partition(".")
    return f"{group.capitalize()}: {name.replace('_', ' ')}"


def verdicts(artifacts: Iterable[Artifact]) -> dict[str, tuple[str, str]]:
    """The verdict and the note for each statement that a fact check looked at."""
    found: dict[str, tuple[str, str]] = {}
    for artifact in artifacts:
        if artifact.kind != FACT_CHECK_KIND:
            continue
        try:
            checked = artifact.as_model(FactCheck).claims
        except ValueError:  # an old or damaged check: the claims stay without a verdict
            continue
        found.update({claim.statement: (claim.verdict, claim.note) for claim in checked})
    return found


def findings(artifact: Artifact, checked: Mapping[str, tuple[str, str]]) -> Findings:
    claims = []
    for claim in artifact.claims:
        verdict, note = checked.get(claim.statement, (None, ""))
        claims.append(
            CheckedStatement(claim.statement, claim.basis, claim.evidence_ids, verdict, note)
        )
    return Findings(tuple(claims), artifact.evidence)


def readable(artifact: Artifact) -> str:
    """The result as Markdown. One that no longer meets its contract is shown as it is stored.

    A citation is the number of its source in :attr:`Findings.sources`, not an id.
    """
    try:
        text = artifact_markdown(artifact)
    except ValueError:
        return "```json\n" + json.dumps(artifact.data, indent=2, ensure_ascii=True) + "\n```"
    for number, source in enumerate(artifact.evidence, 1):
        text = text.replace(source.id, str(number))
    return text


def web_address(source: str) -> str | None:
    """``source`` if it is a page that a browser may open."""
    return source if source.startswith(("https://", "http://")) else None
