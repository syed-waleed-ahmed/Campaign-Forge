"""The offline answer of the campaign assistant (ADR-062).

It says that it is simulated and what the campaign has. It knows a few fixed sentences, such
as "Change the tone to warm" or, with a fact called "Price", "Change the price to 35 EUR", so
that the demo and the tests can show a proposal.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ...agents.assistant import AGENT_ID, QUESTION_MARK
from ...domain.facts import FactKind
from ...providers.base import CompletionRequest
from .request import Responder, prompt_of

_QUESTION_RE = re.compile(rf"{re.escape(QUESTION_MARK)}\n(.*)\n\nReturn ONLY", re.DOTALL)
_SET_RE = re.compile(r"(?i)\b(?:change|set) the ([a-z ]+?) to (.+)")
_REWRITE_RE = re.compile(r"(?i)\b(?:shorter|longer|rewrite|rephrase)\b")
_WRITE_RE = re.compile(r"(?i)\b(?:write|generate)\b.*\bagain\b")
_TEXT_RE = re.compile(r"^- (\w+): (.+)$", re.MULTILINE)
_FACT_RE = re.compile(
    rf"^(\S.*?) \((?:{'|'.join(kind.value for kind in FactKind)})\): ", re.MULTILINE
)


def _answer(request: CompletionRequest) -> str:
    prompt = prompt_of(request)
    found = _QUESTION_RE.search(prompt)
    question = found.group(1).strip() if found else ""
    data = prompt.split("\nRules:\n")[0]
    texts = _TEXT_RE.findall(data)
    proposal = _proposal(question, texts, _FACT_RE.findall(data))
    if proposal:
        answer = "Simulated answer: this is the change you asked for. Nothing is changed yet."
    else:
        titles = ", ".join(facts.split(",")[0] for _, facts in texts) or "none yet"
        answer = (
            "Simulated answer: the offline demo does not read your question. "
            f"The texts of this campaign: {titles}."
        )
    return json.dumps(
        {
            "answer": answer,
            "proposals": [proposal] if proposal else [],
            "summary": f"Simulated summary. The last message was: {question[:200]}",
        }
    )


def _proposal(
    question: str, texts: list[tuple[str, str]], facts: list[str]
) -> dict[str, Any] | None:
    if wish := _SET_RE.search(question):
        name, value = wish.group(1).strip().lower(), wish.group(2).rstrip(". ")
        if fact := next((fact for fact in facts if fact.lower() == name), None):
            return {"action": "change_fact", "fact": fact, "value": value}
        return {"action": "change_brief", "fields": {name.replace(" ", "_"): value}}
    if not texts:
        return None
    on_page = (name for name, facts in texts if "open on the user's page" in facts)
    name = next(on_page, texts[0][0])
    if _WRITE_RE.search(question):
        return {"action": "generate_text", "text": name}
    if _REWRITE_RE.search(question):
        return {"action": "refine_text", "text": name, "part": "", "instruction": question[:500]}
    return None


RESPONDERS: dict[str, Responder] = {AGENT_ID: _answer}
