"""How well the fact sheet marks wrong figures: precision and recall on labelled texts.

Each text in ``data/facts.json`` lists the exact words that should be marked. Nothing here
calls a model, so the result is the same every time and a test holds it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from campaign_forge.domain.campaign import BriefDraft, CampaignDates
from campaign_forge.domain.facts import Fact
from campaign_forge.evaluation.facts import FactSheet

TEXTS = Path(__file__).parent / "data" / "facts.json"


@dataclass(frozen=True)
class MarkedText:
    id: str
    group: str
    expected: tuple[str, ...]
    marked: tuple[str, ...]

    @property
    def missed(self) -> list[str]:
        return _without(self.expected, self.marked)

    @property
    def wrong(self) -> list[str]:
        """Marks on words that are fine."""
        return _without(self.marked, self.expected)


@dataclass(frozen=True)
class Score:
    texts: int
    expected: int
    found: int
    wrong: int

    @property
    def precision(self) -> float:
        """The share of the marks that are right."""
        marks = self.found + self.wrong
        return round(self.found / marks, 3) if marks else 1.0

    @property
    def recall(self) -> float:
        """The share of the wrong figures that are marked."""
        return round(self.found / self.expected, 3) if self.expected else 1.0


def mark_all() -> list[MarkedText]:
    """Every text of the dataset with what was expected and what is marked."""
    data = json.loads(TEXTS.read_text(encoding="utf-8"))
    sheets = {name: _sheet(value) for name, value in data["sheets"].items()}
    return [
        MarkedText(
            case["id"],
            case["group"],
            tuple(case["marks"]),
            tuple(finding.quote for finding in sheets[case["sheet"]].check(case["text"])),
        )
        for case in data["cases"]
    ]


def _without(quotes: Sequence[str], others: Sequence[str]) -> list[str]:
    """The quotes that have no partner. "5 000" and "5 000 qualified leads" are partners: the
    mark is at the right number."""
    left = list(others)
    alone = []
    for quote in quotes:
        partner = next((other for other in left if quote in other or other in quote), None)
        if partner is None:
            alone.append(quote)
        else:
            left.remove(partner)
    return alone


def score(texts: Iterable[MarkedText]) -> Score:
    texts = list(texts)
    expected = sum(len(text.expected) for text in texts)
    missed = sum(len(text.missed) for text in texts)
    wrong = sum(len(text.wrong) for text in texts)
    return Score(len(texts), expected, expected - missed, wrong)


def _sheet(value: dict[str, Any]) -> FactSheet:
    now = datetime.now(timezone.utc)
    facts = [
        Fact(id=f"fct-{i}", campaign_id="cmp", created_at=now, updated_at=now, **fact)
        for i, fact in enumerate(value["facts"])
    ]
    return FactSheet(facts, BriefDraft(**value["brief"]), CampaignDates(**value["dates"]))
