"""Ask for Italian emails in two ways: with the language of the brief, and in its tone.

Before the brief had a language (ADR-058), "write in Italian" could only stand in the tone.
Both ways run the template "Email sequence" once, for the same product. Code says which
language each field is in, whether the key message is there, and what the run cost. Whether
the Italian is good is for a reader, so the emails are printed. So are the phrases that the
Italian claim rules would note; the app does not use these rules yet.

    python evals/compare_language.py                            # what would be sent, no call
    python evals/compare_language.py --live --provider gemini   # about 2 minutes

An overloaded provider (503) and a rate limit (429) are waited out. The script stops after 40
requests, retries included, names every step that did not finish, and its last line says
whether both ways are complete.
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, live_router

from campaign_forge.agents.claims import CLAIM_RULES
from campaign_forge.agents.fields import fields_for_readers
from campaign_forge.agents.language_check import guess_language, in_wrong_language
from campaign_forge.config import Settings
from campaign_forge.core import BudgetLimits
from campaign_forge.domain.language import language_name
from campaign_forge.domain.wording import find_phrase
from campaign_forge.exceptions import ProviderError, RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import RunResult, WorkflowEngine, default_registry, get_template
from campaign_forge.orchestration.state import RunRecord
from campaign_forge.providers import ProviderRouter

#: How often a run waits for the provider and goes on, and for how long at most.
WAITS, LONGEST_WAIT_S = 5, 300.0
#: How long, when the provider does not say it.
WAIT_S = 60.0
LANGUAGE = "it"
KEY_MESSAGE = "Resi gratuiti per 30 giorni"
TEMPLATE = "email-sequence"

_BRIEF: dict[str, Any] = {
    "product_name": "Borraccia Lena",
    "product_description": (
        "A steel water bottle, 0.5 litres, 32 euros. It keeps water cold for 24 hours and has "
        "a lid that can be repaired. Spare lids cost 6 euros. Sold in our online shop."
    ),
    "target_audience": "People in Italian cities who go to work by train or by bike",
    "goal": "Orders in the online shop",
    "tone": "Warm and plain",
    "channels": ["Email"],
    "key_messages": [KEY_MESSAGE],
}
WAYS: dict[str, CampaignBrief] = {
    "language of the brief": CampaignBrief(**_BRIEF, language=LANGUAGE),
    "written in the tone": CampaignBrief(
        **{**_BRIEF, "tone": "Warm and plain. Write every text in Italian."}
    ),
}


@dataclass(frozen=True)
class Outcome:
    """What one way gave."""

    way: str
    status: str
    #: Every step that did not finish, with its error.
    problems: tuple[str, ...]
    calls: int
    tokens: int
    revisions: int
    models: tuple[str, ...]
    #: The texts by name ("copy", "email"), as far as the run got.
    texts: dict[str, dict[str, Any]]

    @property
    def complete(self) -> bool:
        return not self.problems and "email" in self.texts

    def fields(self) -> Iterator[tuple[str, str]]:
        for name, data in self.texts.items():
            for path, text in fields_for_readers(data):
                yield f"{name}.{path}", text


def waiting_time(result: RunResult) -> float | None:
    """How long to wait until the run can go on. ``None``: it is complete, or waiting does not
    help."""
    busy = [e for e in result.errors.values() if isinstance(e, ProviderError) and e.retryable]
    if result.ok or not busy:
        return None
    hints = [e.retry_after if isinstance(e, RateLimitedError) else None for e in busy]
    longest = max(hint or WAIT_S for hint in hints)
    return longest if longest <= LONGEST_WAIT_S else None


def problems(record: RunRecord) -> tuple[str, ...]:
    """Every step that did not finish, with its error. The steps after it did not start."""
    return tuple(
        f"step {step.step_id!r} {step.status.value}: {step.error or step.detail}"
        for step in record.steps.values()
        if step.status.value not in ("succeeded", "skipped") and (step.error or step.detail)
    )


def write(
    way: str, router: ProviderRouter, *, sleep: Callable[[float], None] = time.sleep
) -> Outcome:
    # No research tools: they answer differently each time and say nothing about the language.
    engine = WorkflowEngine(default_registry(), router)
    limits = BudgetLimits(
        max_llm_calls=MAX_REQUESTS // len(WAYS), max_total_tokens=100_000, max_wall_seconds=1800
    )
    result = engine.start(get_template(TEMPLATE), {"brief": WAYS[way]}, limits=limits)
    for _ in range(WAITS):
        seconds = waiting_time(result)
        if seconds is None:
            break
        print(f"{way}: {'; '.join(problems(result.record))}. Going on in {seconds:.0f} seconds.")
        sleep(seconds)
        result = engine.resume(result.record.run_id)
    record = result.record
    outputs = record.outputs()
    made = {name: outputs[name] for name in ("copy", "email") if name in outputs}
    return Outcome(
        way=way,
        status=" ".join(filter(None, [record.status.value, record.status_reason])),
        problems=problems(record),
        calls=record.llm_calls,
        tokens=record.usage.total_tokens,
        revisions=sum(step.revisions for step in record.steps.values()),
        models=tuple(sorted({item.produced_by.model or "" for item in made.values()})),
        texts={name: dict(item.data) for name, item in made.items()},
    )


def summary(outcome: Outcome) -> str:
    """What code can say about the texts of one way."""
    fields = dict(outcome.fields())
    known = {path: found for path, text in fields.items() if (found := guess_language(text))}
    right = sum(found == LANGUAGE for found in known.values())
    short = guess_language("\n".join(text for path, text in fields.items() if path not in known))
    wrong = [
        f"    {name}{'.' + path if path else ''}: {language_name(found)}"
        for name, data in outcome.texts.items()
        for path, found in in_wrong_language(data, LANGUAGE).items()
    ]
    message = [path for path, text in fields.items() if find_phrase(text, KEY_MESSAGE)]
    claims = [
        f"    {path}: {phrase.quote!r} ({phrase.category})"
        for path, text in fields.items()
        for phrase in CLAIM_RULES[LANGUAGE].find(text)
    ]
    return "\n".join(
        [
            f"== {outcome.way} ==",
            f"  run: {outcome.status}, {outcome.calls} calls, {outcome.tokens:,} tokens, "
            f"{outcome.revisions} revised, by {', '.join(outcome.models) or 'nobody'}",
            *(f"  {problem}" for problem in outcome.problems),
            f"  published fields in {language_name(LANGUAGE)}: {right} of {len(known)}",
            f"  the {len(fields) - len(known)} fields too short to tell, read together: "
            f"{language_name(short) if short else 'not clear'}",
            f"  fields in another language: {len(wrong) or 'none'}",
            *wrong,
            f"  key message word for word in: {', '.join(message) or 'no field'}",
            f"  phrases that the Italian claim rules would note: {len(claims) or 'none'}",
            *claims,
        ]
    )


def emails(outcome: Outcome) -> str:
    """The emails of one way, for a reader."""
    lines = [f"-- {outcome.way} --"]
    for number, email in enumerate(outcome.texts.get("email", {}).get("emails", []), start=1):
        lines += [
            f"\n[{number}] day {email['send_day']}: {email['subject']}",
            f"    {email['preview_text']}",
            email["body"],
            f"    > {email['call_to_action']}",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask for Italian emails in two ways.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    args = parser.parse_args(argv)

    steps = get_template(TEMPLATE).steps
    least = len(steps) + sum(step.review is not None for step in steps)
    print(
        f"{len(WAYS)} runs of {TEMPLATE!r} at {args.provider}: {least * len(WAYS)} calls when "
        f"no text is revised, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    if isinstance(sys.stdout, io.TextIOWrapper):  # a model may write what the console cannot
        sys.stdout.reconfigure(encoding="utf-8")
    gate = Gate(PER_MINUTE[args.provider])
    router = live_router(Settings(), args.provider, gate, retries=4)  # as many as in the app
    outcomes = [write(way, router) for way in WAYS]
    print("\n".join(f"\n{summary(outcome)}" for outcome in outcomes))
    print("\n" + "\n\n".join(map(emails, outcomes)))
    print(f"\n{gate.sent} requests sent to {args.provider}.")
    failed = [outcome for outcome in outcomes if not outcome.complete]
    for outcome in failed:
        print(f"NOT COMPLETE: {outcome.way}: {(*outcome.problems, outcome.status)[0]}")
    if not failed:
        print("COMPLETE: both ways wrote all their texts.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
