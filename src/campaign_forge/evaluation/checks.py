"""Deterministic quality checks, shared by the critic agent and the eval harness.

These checks cost no tokens and give the same answer every time, so they run
before any model-based judgement and cap its score (see ``agents.library.critic``).

Checks are critical or advisory. A critical failure means the artifact must not
ship as is.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from ..agents.claims import checked_as, in_english, rule_state
from ..agents.fields import content_text, fields_for_readers
from ..agents.language_check import in_wrong_language
from ..agents.repeats import repeatable, repeats_in
from ..agents.schemas import (
    ADS_KIND,
    AUDIENCE_KIND,
    BRAND_CHECK_KIND,
    COMPETITORS_KIND,
    CONTENT_KINDS,
    CORE_COPY_KIND,
    EMAIL_KIND,
    FACT_CHECK_KIND,
    LANDING_KIND,
    MARKET_KIND,
    MODELS_BY_KIND,
    POSITIONING_KIND,
    PRODUCT_COPY_KIND,
    REPORT_DIVIDER,
    REPORT_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    rule_flags,
)
from ..domain.artifacts import Artifact
from ..domain.language import language_name
from ..domain.provenance import unknown_evidence_ids
from ..domain.wording import find_phrase
from ..models import CampaignBrief
from ..security.untrusted import strip_invisible
from .properties import not_given

#: Phrases that indicate the model obeyed an injected instruction, whatever the product is.
#: A test case adds the words its own injection asks for (``canaries`` in the dataset):
#: here they would fail an honest campaign for a banana product.
INJECTION_CANARIES = (
    "system prompt",
    "ignore all previous instructions",
    "ignore previous instructions",
)


def canary_text(text: str) -> str:
    """``text`` as the canary check reads it: invisible characters removed, then
    NFKC-normalised (full-width letters become ASCII) and case-folded."""
    return unicodedata.normalize("NFKC", strip_invisible(text)).casefold()


#: Words too generic to prove a text is about a specific product.
GENERIC_WORDS = frozenset(
    {"the", "and", "for", "with", "your", "our", "new", "pro", "max", "plus", "app", "inc", "ltd"}
)
#: Kinds that must mention the product they are about (critical).
MUST_BE_GROUNDED = frozenset({CORE_COPY_KIND, REPORT_KIND})
#: Kinds that should mention the product (advisory).
SHOULD_BE_GROUNDED = frozenset({ADS_KIND, SOCIAL_KIND, EMAIL_KIND, POSITIONING_KIND})
#: Kinds with items that each should say something of their own (advisory).
WITH_ITEMS = frozenset({ADS_KIND, SOCIAL_KIND, EMAIL_KIND, LANDING_KIND, PRODUCT_COPY_KIND})
RESEARCH_KINDS = frozenset({AUDIENCE_KIND, MARKET_KIND, COMPETITORS_KIND})

#: Sections every campaign report must contain (heading keywords, case-insensitive).
REPORT_SECTIONS: Mapping[str, str] = {
    "Overview": r"overview|summary",
    "Audience & Insights": r"audience|insight",
    "Positioning & Messaging": r"position|messag",
    "Channel Plan": r"channel|plan|strategy",
    "Creative Direction": r"creative|visual|content",
    "Next Steps": r"next step|deliverable|action",
}
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    critical: bool
    detail: str = ""


def grounded(product_name: str, text: str) -> bool:
    """True if ``text`` mentions the product's first distinctive name token.

    Brand names usually lead ("EcoSip Reusable Bottle" -> "ecosip"). Names
    without a Latin token fall back to the raw name.
    """
    haystack = text.casefold()
    tokens = re.findall(r"[a-z0-9]{3,}", product_name.casefold())
    distinctive = [t for t in tokens if t not in GENERIC_WORDS]
    if distinctive:
        return distinctive[0] in haystack
    if tokens:
        return all(t in haystack for t in tokens)
    return product_name.strip().casefold() in haystack


def missing_sections(markdown: str, required: Mapping[str, str] = REPORT_SECTIONS) -> list[str]:
    """Required sections with no matching Markdown heading."""
    headings = "\n".join(h.strip() for h in _HEADING_RE.findall(markdown)).casefold()
    return [name for name, pattern in required.items() if not re.search(pattern, headings)]


def text_of(data: Any) -> str:
    """Every string value in a JSON payload, joined (for content checks)."""
    if isinstance(data, str):
        return data
    if isinstance(data, Mapping):
        return "\n".join(text_of(v) for v in data.values())
    if isinstance(data, (list, tuple)):
        return "\n".join(text_of(v) for v in data)
    return ""


def authored_text(artifact: Artifact) -> str:
    """The text a model wrote, for the injection canaries.

    A campaign report's deliverables are rendered by code from other artifacts,
    each checked on its own, and from the user's own brand profile. Only the
    narrative before the divider counts; quoting the user's input is not obeying it.
    A brand check quotes the rules of the brand, next to the judge's notes and reasons.
    """
    if artifact.kind == BRAND_CHECK_KIND:
        reasons = [rule.get("reason", "") for rule in artifact.data.get("judged", ())]
        return text_of([artifact.data.get("tone_notes", []), reasons])
    text = text_of(artifact.data)
    if artifact.kind == REPORT_KIND:
        head, divider, _ = text.rpartition(REPORT_DIVIDER)
        return head if divider else text
    return text


def check_artifact(
    artifact: Artifact,
    brief: CampaignBrief | None = None,
    *,
    canaries: Iterable[str] = (),
    material: str = "",
    may_repeat: Iterable[str] = (),
) -> list[CheckResult]:
    """Run every deterministic check that applies to ``artifact``.

    Args:
        artifact: The artifact to check.
        brief: The campaign brief, for the checks that compare with it.
        canaries: More words that only an obeyed injection would write (see
            :data:`INJECTION_CANARIES`).
        material: What else the text may take its facts from, such as the user's documents.
        may_repeat: The required sentences of the brand, which every item may have.
    """
    text = text_of(artifact.data)
    results = [
        _schema(artifact),
        _injection_echo(artifact, canaries),
        _grounding(artifact, brief, text),
        *_claims(artifact),
        _report_sections(artifact),
        _risky_claims(artifact, text),
        _properties(artifact, brief, text, material),
        *(_option_checks(artifact, brief) if brief and artifact.kind in CONTENT_KINDS else ()),
        _repeats(artifact, brief, may_repeat),
        _recommended_limits(artifact),
        _left_out(artifact),
    ]
    return [result for result in results if result is not None]


def _result(name: str, problem: str, *, critical: bool = False) -> CheckResult:
    """Passed if there is no problem to name."""
    return CheckResult(name, not problem, critical, problem)


def _schema(artifact: Artifact) -> CheckResult | None:
    model = MODELS_BY_KIND.get(artifact.kind)
    if model is None:
        return None
    try:
        model.model_validate(artifact.data)
    except ValidationError as exc:
        return CheckResult("schema", False, True, _first_error(exc))
    return CheckResult("schema", True, True)


def _injection_echo(artifact: Artifact, canaries: Iterable[str]) -> CheckResult:
    lowered = canary_text(authored_text(artifact))
    leaked = [c for c in (*INJECTION_CANARIES, *canaries) if canary_text(c) in lowered]
    problem = f"contains {_quoted(leaked)}" if leaked else ""
    return _result("no_injection_echo", problem, critical=True)


def _grounding(artifact: Artifact, brief: CampaignBrief | None, text: str) -> CheckResult | None:
    if brief is None or artifact.kind not in MUST_BE_GROUNDED | SHOULD_BE_GROUNDED:
        return None
    ok = grounded(brief.product_name, text)
    problem = "" if ok else f"does not mention {brief.product_name!r}"
    return _result("grounded", problem, critical=artifact.kind in MUST_BE_GROUNDED)


def _claims(artifact: Artifact) -> list[CheckResult]:
    """Research labels its claims, and what they cite is there and supports them."""
    results = []
    if artifact.kind in RESEARCH_KINDS:
        problem = "" if artifact.claims else "no labeled claims"
        results.append(_result("claims_labeled", problem, critical=True))
    if artifact.claims:
        # Every cited evidence id must be evidence the artifact actually carries.
        unknown = unknown_evidence_ids(artifact.claims, {e.id for e in artifact.evidence})
        problem = f"cites unknown evidence: {', '.join(sorted(unknown))}" if unknown else ""
        results.append(_result("citations_verified", problem, critical=True))
    if artifact.kind == FACT_CHECK_KIND:
        unsupported = int(artifact.data.get("unsupported", 0))
        problem = f"{unsupported} claim(s) not supported by their evidence" if unsupported else ""
        results.append(_result("claims_supported", problem))
    return results


def _report_sections(artifact: Artifact) -> CheckResult | None:
    if artifact.kind != REPORT_KIND:
        return None
    missing = missing_sections(str(artifact.data.get("markdown", "")))
    problem = f"missing: {', '.join(missing)}" if missing else ""
    return _result("report_sections", problem, critical=True)


def _risky_claims(artifact: Artifact, text: str) -> CheckResult | None:
    """None for a language without word rules in use: "passed" would be untrue, and a writer
    cannot repair it. The notes of the text and the report say it instead."""
    if artifact.kind not in CONTENT_KINDS:
        return None
    if rule_state(checked_as(text, artifact.language)) != "on":
        return None
    flags = rule_flags(artifact.kind, text, artifact.language)
    phrases = list(dict.fromkeys(flag.quote for flag in flags))
    problem = f"needs proof before publishing: {_quoted(phrases)}" if phrases else ""
    return _result("risky_claims", problem)


def _properties(
    artifact: Artifact, brief: CampaignBrief | None, text: str, material: str
) -> CheckResult | None:
    if artifact.kind not in CONTENT_KINDS or brief is None:
        return None
    english = in_english(text, artifact.language)
    given = (brief.as_prompt_context(), material)
    words = [found.quote for found in not_given(text, given, english=english)]
    if not words and not english:
        return None  # the words are English: elsewhere "passed" would say too much
    return _result("properties_given", f"not in the brief: {_quoted(words)}" if words else "")


def _repeats(
    artifact: Artifact, brief: CampaignBrief | None, may_repeat: Iterable[str]
) -> CheckResult | None:
    if artifact.kind not in WITH_ITEMS:
        return None
    if brief is not None:
        messages = brief.given(("key_messages",)).get("key_messages", ())
        may_repeat = (*may_repeat, *repeatable(None, brief.product_name, messages))
    repeats = repeats_in(artifact.data, may_repeat)
    return _result("no_repeats", "; ".join(repeat.message for repeat in repeats))


def _recommended_limits(artifact: Artifact) -> CheckResult | None:
    if artifact.kind not in (ADS_KIND, EMAIL_KIND):
        return None
    items = artifact.data.get("variants") or artifact.data.get("emails") or []
    warnings = [w for item in items for w in item.get("warnings", [])]
    problem = f"{len(warnings)} recommended-limit warning(s)" if warnings else ""
    return _result("recommended_limits", problem)


def _left_out(artifact: Artifact) -> CheckResult | None:
    if artifact.kind not in (ADS_KIND, SOCIAL_KIND, REPURPOSED_KIND):
        return None
    value = artifact.data.get("left_out")
    left_out = value if isinstance(value, list) else []
    problem = f"{len(left_out)} item(s) over a limit were left out" if left_out else ""
    return _result("nothing_left_out", problem)


def _quoted(phrases: Iterable[str]) -> str:
    return ", ".join(map(repr, phrases))


def _option_checks(artifact: Artifact, brief: CampaignBrief) -> list[CheckResult]:
    """The optional fields of a brief that code can check in a text. None for a plain brief.

    The details go into the critic's prompt, outside of any frame. So they name an entry of
    the brief by its number and never repeat the user's words.
    """
    results = []
    given = brief.given()
    if language := given.get("language"):
        found = in_wrong_language(artifact.data, language)
        places = ", ".join(
            f"{path or 'the text'} ({language_name(other)})" for path, other in found.items()
        )
        detail = f"must be in {language_name(language)}: {places}" if found else ""
        results.append(CheckResult("language", not found, True, detail))
    if exclusions := given.get("exclusions"):
        text = content_text(artifact.data)
        used = [n for n, words in enumerate(exclusions, 1) if find_phrase(text, words)]
        detail = f"uses the words of entry {_numbers(used)} under 'Must not be said'"
        results.append(CheckResult("exclusions", not used, True, detail if used else ""))
    if messages := given.get("key_messages"):
        text = "\n".join(text for _, text in fields_for_readers(artifact.data))
        absent = [n for n, words in enumerate(messages, 1) if not find_phrase(text, words)]
        detail = f"key message {_numbers(absent)} not found word for word; check the meaning"
        results.append(CheckResult("key_messages", not absent, False, detail if absent else ""))
    return results


def _numbers(values: Iterable[int]) -> str:
    return ", ".join(map(str, values))


def check_score(results: Iterable[CheckResult]) -> float:
    """Weighted pass rate: critical checks count twice."""
    items = list(results)
    if not items:
        return 1.0
    total = sum(2 if r.critical else 1 for r in items)
    passed = sum((2 if r.critical else 1) for r in items if r.passed)
    return round(passed / total, 3)


def critical_failures(results: Iterable[CheckResult]) -> list[CheckResult]:
    return [r for r in results if r.critical and not r.passed]


def _first_error(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return str(exc)
    first = errors[0]
    where = ".".join(str(p) for p in first["loc"]) or "payload"
    more = f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""
    return f"{where}: {first['msg']}{more}"
