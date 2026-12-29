"""The safety reviewer: flags risky claims for a human to check.

It combines rule flags, matched by code, with model flags for what rules miss (for example
discriminatory targeting). A model flag is kept only if its quote really appears in the
deliverable it names, so a model cannot flag text that is not there. Flags are not legal advice.
"""

from __future__ import annotations

from collections.abc import Mapping

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...exceptions import AgentError
from ...providers.base import CompletionRequest, ModelClass
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ..claims import checked_as, rule_state
from ..fields import content_text
from ..schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSED_KIND,
    SAFETY_KIND,
    SOCIAL_KIND,
    ModelSafetyFlags,
    SafetyFlag,
    SafetyReview,
    quoted_in,
    rule_flags,
)
from .common import CUT_NOTICE, agent_output, fit_texts, make_spec

#: Deliverables the safety reviewer reads: (input name, kind).
_REVIEWED: tuple[tuple[str, str], ...] = (
    ("copy", CORE_COPY_KIND),
    ("ads", ADS_KIND),
    ("social", SOCIAL_KIND),
    ("email", EMAIL_KIND),
    ("landing", LANDING_KIND),
    ("product", PRODUCT_COPY_KIND),
    ("repurposed", REPURPOSED_KIND),
    ("article", ARTICLE_KIND),
)
_MAX_REVIEW_CHARS = 8000
_MISSED_BY_RULES = (
    "Task: flag up to 6 risky statements a rule list might miss: unsubstantiated health, "
    "financial or environmental claims, unproven superlatives, discriminatory or "
    "exclusionary targeting. "
)
#: For a language without word rules in use, where the model is the only check.
_WITHOUT_RULES = (
    "Task: no word list was used on these texts, so you are the only check. Flag up to 10 "
    "risky statements: unsubstantiated health, financial or environmental claims, unproven "
    "superlatives, price reductions, claims that time or stock is short, claims about "
    "customers, ratings or awards, discriminatory or exclusionary targeting. "
)


class SafetyReviewerAgent:
    spec = make_spec(
        "safety_reviewer",
        "Safety reviewer",
        "Flags regulated or risky claims (health, finance, green claims, superlatives, "
        "targeting). Flags only, no legal advice.",
        category=AgentCategory.QUALITY,
        inputs=tuple(InputSpec(name=n, kind=k, required=False) for n, k in _REVIEWED),
        output_kind=SAFETY_KIND,
        capabilities=("claim_review", "brand_safety", "compliance_flags"),
        rubric=("accuracy",),
        max_tokens=700,
        model_class=ModelClass.SMALL,
        prompt_version="2",
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        texts = {name: content_text(inputs[name].data) for name, _ in _REVIEWED if name in inputs}
        if not texts:
            raise AgentError(self.spec.id, "needs at least one deliverable to review")
        named = next((inputs[name].language for name in texts if inputs[name].language), None)
        language = checked_as("\n".join(texts.values()), named)
        ruled = rule_state(language) == "on"
        flags: list[SafetyFlag] = []
        for name, text in texts.items():
            flags.extend(rule_flags(name, text, language))
        fitted, cuts = fit_texts(texts, _MAX_REVIEW_CHARS)
        work = "\n\n".join(f"[{name}]\n{text}" for name, text in fitted.items())
        system = with_untrusted_policy(
            "You are a marketing compliance reviewer. You flag risky claims for a human to "
            "check; you do not give legal advice. Respond with one JSON object."
        )
        user = (
            f"Deliverables:\n{frame_untrusted(work, label='deliverables')}\n\n"
            f"{CUT_NOTICE if cuts else ''}"
            f"{_MISSED_BY_RULES if ruled else _WITHOUT_RULES}"
            "Quote each statement exactly as written and name the "
            "deliverable it is in. Return an empty list if nothing is risky.\n\n"
            'Return ONLY a JSON object: {"flags": [{"category": "health", "deliverable": '
            '"copy", "quote": "...", "note": "..."}]}'
        )
        result = ctx.complete_structured(
            self.spec, CompletionRequest.from_prompts(system, user), ModelSafetyFlags
        )
        dropped = 0
        seen = {(f.deliverable, f.quote.casefold()) for f in flags}
        for flag in result.value.flags:
            found = texts.get(flag.deliverable.strip().casefold())
            if found is None or not quoted_in(flag.quote, found):
                dropped += 1  # a flag must quote real content in a real deliverable
                continue
            key = (flag.deliverable.strip().casefold(), flag.quote.casefold())
            if key in seen:
                continue
            seen.add(key)
            flags.append(
                SafetyFlag(
                    category=flag.category,
                    deliverable=flag.deliverable.strip().casefold(),
                    quote=flag.quote,
                    source="model",
                    note=flag.note,
                )
            )
        review = SafetyReview(
            checked=list(texts),
            flags=flags,
            dropped_model_flags=dropped,
            unchecked_language=None if ruled else language,
        )
        notes = [review.digest(), *cuts]
        if dropped:
            notes.append(f"{dropped} model flag(s) dropped: their quote was not in the content")
        return agent_output(self.spec, review, result.responses, notes=notes)
