"""Brand agents: the brand strategist and the brand consistency check.

* ``brand_strategist`` writes a :class:`~campaign_forge.domain.brand.BrandProfile`
  (``brand.profile@1``) from the brief, plus audience research when present, or from the
  text of the brand's own website.
* ``brand_consistency`` checks deliverables against a profile
  (``quality.brand_check@1``). Banned and preferred terms and the required sentences are
  checked by code. A model judge scores the voice and says for each guideline whether the
  work keeps it, in one call, and code decides whether the check passed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any, ClassVar

from pydantic import Field, field_validator

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.brand import BRAND_KIND, BrandProfile, Disclaimer, term_counts
from ...domain.language import language_name
from ...exceptions import AgentError
from ...models import CampaignBrief
from ...providers.base import CompletionRequest, ModelClass
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ..brand_rules import CheckedText, check_rules
from ..fields import ByCode, content_text
from ..schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    BRAND_CHECK_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    BrandCheck,
    JudgedRule,
    MissingSentence,
    TermHit,
    ToneVerdict,
)
from .common import (
    CUT_NOTICE,
    OPTIONAL_AUDIENCE,
    OPTIONAL_BRIEF_WITH_TONE,
    OPTIONAL_SOURCES,
    StructuredAgent,
    agent_output,
    brief_of,
    context,
    fit_texts,
    framed_brief,
    framed_sources,
    make_spec,
    named,
    rendered,
    source_notes,
    with_options,
)

_BRAND = InputSpec(name="brand", kind=BRAND_KIND)
#: What a profile has besides the voice.
_PARTS = (
    "Give 3-5 tone words, 3-5 values, 3-6 'guidelines' (what the content always does), "
    "3-6 'avoid' items (what it never does), 3-8 preferred terms, and 3-8 banned terms: "
    "words or short phrases the brand never uses, such as cliches or claims {source} "
    "cannot support. No term may be both preferred and banned. End with one sentence "
    "on visual style."
)

#: Deliverables a brand check reads, by the name of the input. It needs at least one.
CHECKED_KINDS: dict[str, str] = {
    "copy": CORE_COPY_KIND,
    "ads": ADS_KIND,
    "social": SOCIAL_KIND,
    "email": EMAIL_KIND,
    "landing": LANDING_KIND,
    "product": PRODUCT_COPY_KIND,
    "article": ARTICLE_KIND,
    "repurposed": REPURPOSED_KIND,
}
_MAX_REVIEW_CHARS = 8000


class WrittenProfile(BrandProfile):
    """A profile as a model writes it. Which sentences a brand must print, a person decides."""

    disclaimers: ByCode[list[Disclaimer]] = Field(default_factory=list)

    @field_validator("disclaimers", mode="before")
    @classmethod
    def _none_from_a_model(cls, _: object) -> list[Disclaimer]:
        return []


class BrandStrategistAgent(StructuredAgent):
    spec = make_spec(
        "brand_strategist",
        "Brand strategist",
        "A brand profile: voice, tone words, values, always/never guidelines, preferred and "
        "banned terms, and visual style.",
        category=AgentCategory.STRATEGY,
        inputs=(
            with_options(OPTIONAL_BRIEF_WITH_TONE, "language"),
            OPTIONAL_AUDIENCE,
            OPTIONAL_SOURCES,
        ),
        output_kind=BRAND_KIND,
        capabilities=("branding", "brand_voice", "style_guide"),
        rubric=("on_brief", "distinctiveness", "usability", "consistency"),
        max_tokens=900,
        reviewable=True,
        prompt_version="3",
    )
    output_model: ClassVar[type[BrandProfile]] = WrittenProfile
    role = (
        "You are a brand strategist. You turn a product brief into a practical voice guide "
        "that any writer can follow, with concrete words to use and words to avoid."
    )
    shape = (
        '{"name": "...", "voice": "...", "tone_words": ["..."], "audience": "...", '
        '"values": ["..."], "guidelines": ["..."], "avoid": ["..."], '
        '"preferred_terms": ["..."], "banned_terms": ["..."], "visual_style": "..."}'
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        return self.produce(inputs, ctx, notes=source_notes(inputs))

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        if "brief" not in inputs:
            return self._from_sources(inputs)
        brief = brief_of(inputs)
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{context(inputs, 'audience')}\n\n{framed_sources(inputs)}"
            f"Task: write a brand profile for {named(brief.product_name)}, named after the brand "
            "or product. Describe the voice in 2-3 sentences that fit this tone: "
            f"{named(brief.tone)}. " + _PARTS.format(source="the brief")
        )

    def _from_sources(self, inputs: Mapping[str, Artifact]) -> str:
        sources = framed_sources(inputs)
        if not sources:
            raise AgentError(self.spec.name, "it needs a brief or a source.")
        return (
            f"{sources}"
            "Task: this is text from the website of a brand. Write the profile of that brand "
            "from it, named as the brand calls itself there. Describe in 2-3 sentences the voice "
            "that its texts have now. " + _PARTS.format(source="the text")
        )

    def rules(self, brief: CampaignBrief) -> str:
        if brief.language is None:
            return ""
        return (
            f" The brand writes in {language_name(brief.language)}: give the preferred and banned "
            "terms in that language, and everything else in English."
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (
            f"{len(value.preferred_terms)} preferred and {len(value.banned_terms)} banned term(s)",
        )


class BrandConsistencyAgent:
    """Checks deliverables against a brand profile.

    It passes when no banned term appears in any deliverable, no required sentence is missing,
    the model-judged tone score reaches ``BRAND_TONE_THRESHOLD`` and no guideline is judged as
    broken. One model call, for the voice and the guidelines.
    """

    spec = make_spec(
        "brand_consistency",
        "Brand consistency",
        "Checks content against a brand profile: words and required sentences by code, the "
        "voice and the guidelines by a model judge.",
        category=AgentCategory.QUALITY,
        inputs=(
            _BRAND,
            *(InputSpec(name=n, kind=kind, required=False) for n, kind in CHECKED_KINDS.items()),
        ),
        output_kind=BRAND_CHECK_KIND,
        capabilities=("brand_consistency", "brand_safety", "quality_assurance"),
        rubric=("calibration",),
        max_tokens=1200,
        model_class=ModelClass.SMALL,
        prompt_version="3",
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        brand = inputs["brand"].as_model(BrandProfile)
        texts = {name: content_text(inputs[name].data) for name in CHECKED_KINDS if name in inputs}
        if not texts:
            raise AgentError(self.spec.name, "there is no text to check.")
        hits = [
            TermHit(term=term, deliverable=name, count=count)
            for name, text in texts.items()
            for term, count in term_counts(text, brand.banned_terms).items()
            if count
        ]
        checked = [CheckedText(name, inputs[name].kind, inputs[name].data) for name in texts]
        used = term_counts("\n".join(texts.values()), brand.preferred_terms)
        fitted, cuts = fit_texts(
            {name: rendered(inputs[name]) or text for name, text in texts.items()},
            _MAX_REVIEW_CHARS,
        )
        work = "\n\n".join(f"{name}:\n{text}" for name, text in fitted.items())
        rules = [
            *(JudgedRule(kind="always", rule=rule) for rule in brand.guidelines),
            *(JudgedRule(kind="never", rule=rule) for rule in brand.avoid),
        ]
        system = with_untrusted_policy(
            "You are a brand guardian. You judge only whether the work sounds the way the brand "
            "profile describes"
            + (" and keeps its rules" if rules else "")
            + ". Respond with one JSON object."
        )
        judge_rules, shape = "", '{"score": 4, "notes": ["..."]}'
        if rules:
            numbered = "\n".join(
                f"{number}. {rule.kind.capitalize()}: {rule.rule}"
                for number, rule in enumerate(rules, 1)
            )
            judge_rules = (
                f"\n\nRules to judge:\n{frame_untrusted(numbered, label='brand rules')}\n"
                "Say for each rule by its number whether the work keeps it. A 'Never' rule is kept "
                "when the work does not do it. Give the reason in one short sentence in "
                "English; for a rule that is not kept, quote the words that break it."
            )
            shape = (
                '{"score": 4, "notes": ["..."], '
                '"rules": [{"number": 1, "kept": true, "reason": "..."}]}'
            )
        user = (
            f"Brand profile:\n{frame_untrusted(brand.digest(), label='brand profile')}\n\n"
            "Work to check:\n"
            f"{frame_untrusted(work, label='work under review')}\n\n{CUT_NOTICE if cuts else ''}"
            "Score from 1 (off-brand) to 5 (unmistakably this brand) how well the work matches "
            "the brand's voice and tone words. Give up to 5 short, specific notes in English."
            f"{judge_rules}\n\n"
            f"Return ONLY a JSON object: {shape}"
        )
        result = ctx.complete_structured(
            self.spec, CompletionRequest.from_prompts(system, user), ToneVerdict
        )
        check = BrandCheck(
            brand=brand.name,
            checked=list(texts),
            banned_hits=hits,
            preferred_used=[t for t in brand.preferred_terms if used.get(t)],
            preferred_missing=[t for t in brand.preferred_terms if not used.get(t)],
            tone_score=round((result.value.score - 1) / 4, 3),
            tone_notes=list(result.value.notes),
            missing_sentences=_missing(brand, checked),
            judged=_judged(rules, result.value),
        )
        return agent_output(self.spec, check, result.responses, notes=(check.digest(), *cuts))


def _missing(brand: BrandProfile, texts: list[CheckedText]) -> list[MissingSentence]:
    return [
        MissingSentence(text=result.rule, deliverable=name, count=count)
        for result in check_rules(brand, texts)
        if result.kind == "disclaimer"
        for name, count in Counter(place.text for place in result.places).items()
    ]


def _judged(rules: list[JudgedRule], verdict: ToneVerdict) -> list[JudgedRule]:
    """The rules with what the model said about each. A number that no rule has is ignored."""
    said = {entry.number: entry for entry in reversed(verdict.rules)}
    return [
        rule.model_copy(update={"kept": said[number].kept, "reason": said[number].reason.strip()})
        if number in said
        else rule
        for number, rule in enumerate(rules, 1)
    ]
