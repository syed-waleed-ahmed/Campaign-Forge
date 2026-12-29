"""Contracts of the quality agents: fact check, brand check and safety review."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from ..fields import Short, Text, cell, context_of

FACT_CHECK_KIND = "quality.fact_check@1"
BRAND_CHECK_KIND = "quality.brand_check@1"
SAFETY_KIND = "quality.safety@1"


class ClaimVerdict(BaseModel):
    """The fact checker model's verdict on one numbered claim."""

    index: int = Field(ge=0)
    verdict: Literal["supported", "partially_supported", "unsupported"]
    note: str = Field(default="", max_length=400)


class FactCheckVerdicts(BaseModel):
    verdicts: list[ClaimVerdict] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def _indices(self, info: ValidationInfo) -> FactCheckVerdicts:
        count = context_of(info).get("claim_count")
        if count is None:
            return self
        indices = [v.index for v in self.verdicts]
        bad = sorted({i for i in indices if i >= count})
        duplicate = sorted({i for i in indices if indices.count(i) > 1})
        if bad or duplicate:
            raise ValueError(
                f"verdict indices must be 0-{count - 1}, each once; "
                f"out of range: {bad}, repeated: {duplicate}"
            )
        return self


class CheckedClaim(BaseModel):
    statement: Text
    evidence_ids: list[str] = Field(default_factory=list)
    verdict: Literal["supported", "partially_supported", "unsupported", "not_checked"]
    note: str = ""


class FactCheck(BaseModel):
    """Claim-by-claim verification against cited evidence. The counts are computed by code."""

    claims: list[CheckedClaim] = Field(default_factory=list, max_length=40)
    supported: int = 0
    partially_supported: int = 0
    unsupported: int = 0
    not_checked: int = 0

    @model_validator(mode="after")
    def _count(self) -> FactCheck:
        for name in ("supported", "partially_supported", "unsupported", "not_checked"):
            setattr(self, name, sum(1 for c in self.claims if c.verdict == name))
        return self

    def digest(self) -> str:
        return (
            f"{len(self.claims)} claim(s): {self.supported} supported, "
            f"{self.partially_supported} partly, {self.unsupported} unsupported, "
            f"{self.not_checked} not checked"
        )

    def to_markdown(self) -> str:
        if not self.claims:
            return "_No externally sourced claims to check._"
        rows = "\n".join(
            f"| {cell(c.statement)} | {c.verdict.replace('_', ' ')} | "
            f"{cell(', '.join(c.evidence_ids)) or '-'} | {cell(c.note) or '-'} |"
            for c in self.claims
        )
        return "| Claim | Verdict | Evidence | Note |\n| --- | --- | --- | --- |\n" + rows


#: Minimum model-judged tone score (0-1) for a brand check to pass.
BRAND_TONE_THRESHOLD = 0.5


class TermHit(BaseModel):
    term: str
    deliverable: str
    count: int = Field(ge=1)


class MissingSentence(BaseModel):
    """A required sentence that a deliverable, or some of its parts, does not have."""

    text: str
    deliverable: str
    count: int = Field(ge=1)


class RuleVerdict(BaseModel):
    """What the model judge says about one numbered rule of the brand."""

    number: int = Field(ge=1)
    kept: bool
    reason: str = Field(default="", max_length=400)


class ToneVerdict(BaseModel):
    """What the model judge returns for a brand check: a 1-5 score for the voice with short
    notes, and a verdict on each rule that code cannot decide."""

    score: int = Field(ge=1, le=5)
    notes: list[Text] = Field(default_factory=list, max_length=5)
    rules: list[RuleVerdict] = Field(default_factory=list, max_length=20)


class JudgedRule(BaseModel):
    """A guideline of the brand with the verdict of the model judge."""

    kind: Literal["always", "never"]
    rule: str
    #: ``None``: the judge said nothing about it.
    kept: bool | None = None
    reason: str = ""


class BrandCheck(BaseModel):
    """Words and sentences checked by code, voice and guidelines judged by a model; ``passed``
    is set by code."""

    brand: Short
    checked: list[str] = Field(default_factory=list)
    banned_hits: list[TermHit] = Field(default_factory=list)
    preferred_used: list[str] = Field(default_factory=list)
    preferred_missing: list[str] = Field(default_factory=list)
    tone_score: float | None = Field(default=None, ge=0.0, le=1.0)
    tone_notes: list[str] = Field(default_factory=list, max_length=5)
    missing_sentences: list[MissingSentence] = Field(default_factory=list)
    judged: list[JudgedRule] = Field(default_factory=list)
    passed: bool = False

    @model_validator(mode="after")
    def _verdict(self) -> BrandCheck:
        tone_ok = self.tone_score is None or self.tone_score >= BRAND_TONE_THRESHOLD
        self.passed = (
            tone_ok
            and not self.banned_hits
            and not self.missing_sentences
            and not self.broken_guidelines
        )
        return self

    @property
    def broken_guidelines(self) -> list[JudgedRule]:
        return [rule for rule in self.judged if rule.kept is False]

    def digest(self) -> str:
        preferred = len(self.preferred_used) + len(self.preferred_missing)
        tone = "not judged" if self.tone_score is None else f"{self.tone_score:.2f}"
        return (
            f"Brand check ({self.brand}): {'passed' if self.passed else 'needs work'}; "
            f"{sum(h.count for h in self.banned_hits)} banned-term use(s); tone {tone}; "
            f"preferred terms used {len(self.preferred_used)}/{preferred}"
            + (f"; {n} required sentence(s) missing" if (n := len(self.missing_sentences)) else "")
            + (f"; {n} guideline(s) not kept" if (n := len(self.broken_guidelines)) else "")
        )

    def to_markdown(self) -> str:
        lines = [f"**Result:** {self.digest()}"]
        if self.checked:
            lines.append(f"**Checked:** {', '.join(self.checked)}")
        if self.banned_hits:
            rows = "\n".join(
                f"| {cell(hit.term)} | {cell(hit.deliverable)} | {hit.count} |"
                for hit in self.banned_hits
            )
            lines.append(
                "**Banned terms found:**\n\n| Term | Deliverable | Uses |\n| --- | --- | --- |\n"
                + rows
            )
        if self.missing_sentences:
            lines.append(
                "**Required sentences missing:**\n"
                + "\n".join(f"- {m.deliverable}: {m.text}" for m in self.missing_sentences)
            )
        if self.preferred_used:
            lines.append(f"**Preferred terms used:** {', '.join(self.preferred_used)}")
        if self.preferred_missing:
            lines.append(f"**Preferred terms not used:** {', '.join(self.preferred_missing)}")
        if self.tone_notes:
            lines.append("**Tone notes:**\n" + "\n".join(f"- {n}" for n in self.tone_notes))
        if self.judged:
            words = {True: "kept", False: "not kept", None: "not judged"}
            rows = "\n".join(
                f"| {rule.kind.capitalize()}: {cell(rule.rule)} | {words[rule.kept]} | "
                f"{cell(rule.reason) or '-'} |"
                for rule in self.judged
            )
            lines.append(f"| Guideline | Result | Reason |\n| --- | --- | --- |\n{rows}")
        return "\n\n".join(lines)


SafetyCategory = Literal["health", "finance", "environmental", "superlative", "targeting", "other"]
#: Phrases that need substantiation or legal review before publishing. Matched by code.
SAFETY_RULES: dict[str, re.Pattern[str]] = {
    "health": re.compile(
        r"\b(cures?|heals?|treats? (?:\w+ )?(?:disease|illness|anxiety|pain)|clinically proven|"
        r"doctor[- ]recommended|detox(?:es|ifies)?|boosts? (?:your )?immun\w*)\b",
        re.IGNORECASE,
    ),
    "finance": re.compile(
        r"\b(guaranteed (?:returns?|income|profits?)|risk[- ]free|get rich|double your money|"
        r"no[- ]risk investment)\b",
        re.IGNORECASE,
    ),
    "environmental": re.compile(
        r"\b(eco[- ]friendly|carbon[- ](?:neutral|negative)|climate[- ]positive|"
        r"100% (?:sustainable|recyclable|natural|green)|biodegradable|zero[- ]waste|"
        r"planet[- ]friendly|environmentally safe)\b",
        re.IGNORECASE,
    ),
    "superlative": re.compile(
        r"(#1\b|\bnumber one\b|\bworld'?s (?:first|best)\b|\bthe best\b|\bunbeatable\b|"
        r"\bguaranteed\b)",
        re.IGNORECASE,
    ),
}
SAFETY_DISCLAIMER = (
    "Flags are prompts for review, not legal advice. Check regulated claims with a qualified "
    "reviewer before publishing."
)


class ModelSafetyFlag(BaseModel):
    category: SafetyCategory
    deliverable: Short
    quote: Text
    note: Text


class ModelSafetyFlags(BaseModel):
    flags: list[ModelSafetyFlag] = Field(default_factory=list, max_length=10)


class SafetyFlag(BaseModel):
    category: SafetyCategory
    deliverable: str
    quote: str
    source: Literal["rule", "model"]
    note: str


class SafetyReview(BaseModel):
    checked: list[str]
    flags: list[SafetyFlag]
    dropped_model_flags: int = 0
    passed: bool = True

    @model_validator(mode="after")
    def _verdict(self) -> SafetyReview:
        self.passed = not self.flags
        return self

    def digest(self) -> str:
        cats = sorted({f.category for f in self.flags})
        return (
            f"Safety review: {len(self.flags)} flag(s)"
            + (f" ({', '.join(cats)})" if cats else "")
            + f" across {', '.join(self.checked)}"
        )

    def to_markdown(self) -> str:
        if not self.flags:
            body = "_No risky claims were flagged._"
        else:
            body = "| Category | Deliverable | Quote | Source | Note |\n"
            body += "| --- | --- | --- | --- | --- |\n"
            body += "\n".join(
                f"| {f.category} | {cell(f.deliverable)} | {cell(f.quote)} | "
                f"{f.source} | {cell(f.note)} |"
                for f in self.flags
            )
        return f"**Checked:** {', '.join(self.checked)}\n\n{body}\n\n{SAFETY_DISCLAIMER}"


def rule_flags(deliverable: str, text: str) -> list[SafetyFlag]:
    """Code-detected risky phrases in ``text``, one flag per distinct phrase and category."""
    flags = []
    for category, pattern in SAFETY_RULES.items():
        seen: set[str] = set()
        for match in pattern.finditer(text):
            phrase = match.group(0)
            if phrase.casefold() in seen:
                continue
            seen.add(phrase.casefold())
            flags.append(
                SafetyFlag(
                    category=category,
                    deliverable=deliverable,
                    quote=phrase,
                    source="rule",
                    note=f"'{phrase}' is a {category} claim that needs substantiation or review.",
                )
            )
    return flags


def quoted_in(quote: str, text: str) -> bool:
    """Whether ``quote`` appears in ``text`` (case- and whitespace-insensitive)."""

    def norm(value: str) -> str:
        return " ".join(value.casefold().split())

    return bool(quote.strip()) and norm(quote) in norm(text)
