"""How well the word rules for claims work, measured on labelled sentences (ADR-058).

``datasets/claims.json`` holds one sentence per line in the style of marketing copy: risky ones
with the phrase that needs proof, and ordinary ones that no rule may touch. The same person
wrote the sentences and the rules, so the numbers show that the rules do what they are meant
to do and catch a mistake in a later change. They do not say how often a rule is right about
texts from the wild.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from importlib import resources

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from ..agents.claims import CLAIM_RULES, ClaimRules, Phrase, rule_state
from ..domain.notes import RuleState, SafetyCategory

SAME_AUTHOR = (
    "The sentences and the rules have the same author, so expect lower numbers for texts from "
    "elsewhere."
)


class LabelledText(BaseModel):
    """A sentence, and what a rule should find in it: nothing without a ``category``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    language: str
    text: str
    category: SafetyCategory | None = None
    quote: str = ""

    @model_validator(mode="after")
    def _label(self) -> LabelledText:
        if (self.category is None) != (not self.quote) or self.quote not in self.text:
            raise ValueError("a risky sentence needs a category and a quote from its text")
        return self

    def names(self, phrase: Phrase) -> bool:
        """Whether ``phrase`` is the labelled one: the same category and shared words."""
        start = self.text.find(self.quote)
        overlaps = phrase.start < start + len(self.quote) and start < phrase.end
        return self.category == phrase.category and overlaps


class ClaimScore(BaseModel):
    """The rules of one language against the labelled sentences, for one category or for all."""

    language: str
    category: SafetyCategory | None = None
    risky: int
    found: int
    false_alarms: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def precision(self) -> float:
        """The share of the findings that are right."""
        findings = self.found + self.false_alarms
        return round(self.found / findings, 3) if findings else 1.0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def recall(self) -> float:
        """The share of the risky sentences whose phrase is found."""
        return round(self.found / self.risky, 3) if self.risky else 1.0


class LanguageScore(BaseModel):
    language: str
    #: Whether the app uses these rules. They are measured either way.
    rules: RuleState
    ordinary: int
    total: ClaimScore
    categories: list[ClaimScore]
    #: Risky sentences without a finding, and words that were found by mistake.
    missed: list[str]
    mistaken: list[str]


def load_claim_texts() -> list[LabelledText]:
    path = resources.files("campaign_forge.evaluation").joinpath("datasets") / "claims.json"
    return [LabelledText.model_validate(row) for row in json.loads(path.read_text("utf-8"))]


def measure_claims(
    texts: Iterable[LabelledText], rules: Mapping[str, ClaimRules] = CLAIM_RULES
) -> list[LanguageScore]:
    """Precision and recall of every language in ``rules``, whether or not it is switched on."""
    rows = list(texts)
    return [
        _measure(name, one, [row for row in rows if row.language == name])
        for name, one in rules.items()
    ]


def _measure(language: str, rules: ClaimRules, rows: list[LabelledText]) -> LanguageScore:
    found: dict[SafetyCategory, int] = dict.fromkeys(rules.patterns, 0)
    false: dict[SafetyCategory, int] = dict.fromkeys(rules.patterns, 0)
    missed: list[str] = []
    mistaken: list[str] = []
    for row in rows:
        phrases = rules.find(row.text)
        for phrase in phrases:
            # A second phrase of the labelled kind in the same sentence is right as well.
            if phrase.category != row.category:
                false[phrase.category] += 1
                mistaken.append(f"{phrase.quote!r} in {row.text!r}")
        if row.category is not None:
            if any(map(row.names, phrases)):
                found[row.category] += 1
            else:
                missed.append(row.text)
    scores = [
        ClaimScore(
            language=language,
            category=category,
            risky=sum(row.category == category for row in rows),
            found=found[category],
            false_alarms=false[category],
        )
        for category in rules.patterns
    ]
    return LanguageScore(
        language=language,
        rules=rule_state(language),
        ordinary=sum(row.category is None for row in rows),
        total=ClaimScore(
            language=language,
            risky=sum(score.risky for score in scores),
            found=sum(score.found for score in scores),
            false_alarms=sum(score.false_alarms for score in scores),
        ),
        categories=scores,
        missed=missed,
        mistaken=mistaken,
    )
