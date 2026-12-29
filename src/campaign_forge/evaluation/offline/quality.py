"""Offline answers of the reviewing agents and of the campaign reporter."""

from __future__ import annotations

import json
import re

from ...providers.base import CompletionRequest
from ..checks import DEFAULT_RUBRIC, RUBRICS
from .request import Responder, product_of, prompt_of

_QUESTION_RE = re.compile(r"^(\d+)\. ", re.MULTILINE)
_CLAIM_RE = re.compile(r"^Claim (\d+):", re.MULTILINE)


def _critic(request: CompletionRequest) -> str:
    _, asked, questions = prompt_of(request).rpartition("\nQuestions:\n")
    if asked:
        numbers = _QUESTION_RE.findall(questions)
        return json.dumps(
            {
                "answers": [
                    {"question": int(n), "quote": "", "reason": "", "answer": "yes"}
                    for n in numbers
                ],
                "instructions": "",
            }
        )
    criteria = {c for rubric in RUBRICS.values() for c in rubric} | set(DEFAULT_RUBRIC)
    return json.dumps(
        {
            "scores": dict.fromkeys(sorted(criteria), 4),
            "issues": [],
            "instructions": "Keep the strongest headline first.",
            "summary": "Solid, on-brief work.",
        }
    )


def _fact_check(request: CompletionRequest) -> str:
    indices = sorted({int(i) for i in _CLAIM_RE.findall(prompt_of(request))})
    return json.dumps(
        {
            "verdicts": [
                {"index": i, "verdict": "supported", "note": "Matches the evidence."}
                for i in indices
            ]
        }
    )


def _brand_tone(_: CompletionRequest) -> str:
    """A score, because an answer needs one, and no word on the rules: they are not judged."""
    return json.dumps(
        {"score": 4, "notes": ["Simulated: the offline demo does not judge the texts."]}
    )


def _report_narrative(request: CompletionRequest) -> str:
    product = product_of(request)
    sections = {
        "Overview": f"This campaign introduces {product} to a busy, reliability-minded audience.",
        "Audience & Insights": "The audience researches first and distrusts flimsy products.",
        "Positioning & Messaging": f"{product} is positioned as the everyday essential that lasts.",
        "Channel Plan": "Effort is split across the brief's channels with a two-phase timeline.",
        "Creative Direction": "Warm, natural visuals show the product in real daily routines.",
        "Next Steps": "Approve the copy, brief the designer, and schedule the first posts.",
    }
    filler = (
        " The team should keep every message consistent with the positioning, measure "
        "results weekly against the agreed KPIs, and adjust the channel mix after the first "
        "phase based on what the data shows."
    )
    return "\n\n".join(f"## {title}\n\n{body}{filler}" for title, body in sections.items())


RESPONDERS: dict[str, Responder] = {
    "critic": _critic,
    "fact_checker": _fact_check,
    "brand_consistency": _brand_tone,
    "safety_reviewer": lambda request: json.dumps({"flags": []}),
    "campaign_reporter": _report_narrative,
}
