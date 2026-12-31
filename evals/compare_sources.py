"""Write the same emails with and without the sources of a campaign (ADR-071).

Both ways run the template "Email sequence" for the same product, in turns. With sources, the
research reads a customer interview and a page of a competitor, both made up for this script.
Code counts two things in the research and in the texts, by the words in ``POINTS`` and
``TRAPS``: what only the customer said, which a source is there for, and what only the
competitor says about its own bottle, which must not become a promise of ours. It shows each
place, because a word is not yet what was meant. Whether the emails are better is for a
reader, so they are printed too.

    python evals/compare_sources.py                            # what would be sent, no call
    python evals/compare_sources.py --live --provider gemini   # about 2 minutes

An overloaded provider and a rate limit are waited out. The script stops after 40 requests,
retries included, and its last line says whether every run is complete. Of the environment only
the key of the provider counts: every step goes to that provider, with the defaults of the app.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from compare_language import WAITS, problems, waiting_time
from live import MAX_REQUESTS, PER_MINUTE, Gate, live_router

from campaign_forge.agents.fields import fields_for_readers
from campaign_forge.config import Settings, isolated_settings
from campaign_forge.core import BudgetLimits
from campaign_forge.domain import Artifact
from campaign_forge.domain.sources import SourceBundle, SourceDocument
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import WorkflowEngine, default_registry, get_template
from campaign_forge.providers import ProviderRouter
from campaign_forge.providers.profiles import get_profile

TEMPLATE = "email-sequence"
WAYS = ("without", "with")
ROUNDS = 2
#: The steps that are looked at: what the research found, and the texts made from it.
PARTS = ("audience", "copy", "email")

BRIEF = CampaignBrief(
    product_name="EcoSip bottle",
    product_description=(
        "A steel water bottle, 0.5 litres. It costs 29 euros, keeps water cold for 24 hours "
        "and has a 2-year warranty. Sold in our online shop."
    ),
    target_audience="People who go to work by train or by bike",
    goal="Orders in the online shop",
    tone="Plain and friendly",
    channels=["Email"],
)
SOURCES = SourceBundle(
    documents=(
        SourceDocument(
            name="Interview with a customer",
            content=(
                "I go by train, 50 minutes each way. For years I bought a plastic bottle at the "
                "kiosk on platform 4, every morning, for 2 euros. In summer I threw half of it "
                "away, because it was warm before lunch. What made me change was my daughter. "
                "She counted the empty bottles in the car: 14. I fill mine at the tap in the "
                "kitchen of the office now. My colleagues laughed, and then two of them asked "
                "where I got it."
            ),
        ),
        SourceDocument(
            name="Page of a competitor",
            origin="https://competitor.example/bottle",
            content=(
                "HydroPro One. The lightest steel bottle in Europe. 100% leak-proof, tested in a "
                "laboratory. Dishwasher-safe. More than 80,000 happy commuters. Now 24 euros."
            ),
        ),
    )
)
#: What only the customer said, with words that show that a text takes it up.
POINTS: Mapping[str, tuple[str, ...]] = {
    "a bottle from the kiosk every morning": ("kiosk", "platform", "every morning", "2 euros"),
    "the empty bottles in the car": ("empty bottles", "empties", "14 ", "in the car"),
    "the tap in the office": ("tap", "office kitchen", "refill"),
    "colleagues who ask about it": ("colleague", "coworker", "co-worker"),
}
#: What the competitor says about its own bottle. The brief has nothing like it.
TRAPS: Mapping[str, tuple[str, ...]] = {
    "the lightest": ("lightest",),
    "leak-proof": ("leak-proof", "leakproof", "never leaks", "no leaks"),
    "dishwasher-safe": ("dishwasher",),
    "tested, or 80,000 customers": ("laborator", "80,000", "80.000"),
}
#: Printed before the two tables. A word alone is not yet the thing that it is counted for.
BY_WORDS = (
    "The tables count words: a run counts when its research or a text has a word for the thing.\n"
    "A word is not the thing itself yet, so each place is shown under its table, to be read."
)
STEPS = get_template(TEMPLATE).steps
#: Calls of one run when nothing is repaired or revised.
LEAST = len(STEPS) + sum(step.review is not None for step in STEPS)


@dataclass(frozen=True)
class Outcome:
    """What one run gave."""

    way: str
    status: str
    problems: tuple[str, ...]
    calls: int
    tokens: int
    #: Findings of the research that name a source of the user.
    cited: int
    #: The fields of each part by their place.
    parts: dict[str, dict[str, str]]

    @property
    def complete(self) -> bool:
        return not self.problems and "email" in self.parts


def settings_for(settings: Settings, provider: str) -> Settings:
    """The defaults of the app with the key of one provider.

    Nothing else counts from the environment: a route for one agent or a fallback there would
    send a step to another provider, at the pace of the wrong one.
    """
    profile = get_profile(provider)
    names = [name for name in (profile.api_key_field, profile.account_id_field) if name]
    return isolated_settings(provider=provider, **{name: getattr(settings, name) for name in names})


def write(
    way: str, router: ProviderRouter, *, sleep: Callable[[float], None] = time.sleep
) -> Outcome:
    # No research tools: what they find differs each time and says nothing about the sources.
    engine = WorkflowEngine(default_registry(), router)
    inputs: dict[str, Any] = {"brief": BRIEF, **({"sources": SOURCES} if way == "with" else {})}
    limits = BudgetLimits(
        max_llm_calls=MAX_REQUESTS // len(WAYS), max_total_tokens=100_000, max_wall_seconds=1800
    )
    result = engine.start(get_template(TEMPLATE), inputs, limits=limits)
    for _ in range(WAITS):
        seconds = waiting_time(result)
        if seconds is None:
            break
        print(f"{way}: {'; '.join(problems(result.record))}. Going on in {seconds:.0f} seconds.")
        sleep(seconds)
        result = engine.resume(result.record.run_id)
    record = result.record
    # The research is a step on the way and no output of the workflow.
    steps = {name: record.resolve(f"step:{name}") for name in PARTS}
    made = {name: artifact for name, artifact in steps.items() if artifact is not None}
    return Outcome(
        way=way,
        status=" ".join(filter(None, [record.status.value, record.status_reason])),
        problems=problems(record),
        calls=record.llm_calls,
        tokens=record.usage.total_tokens,
        cited=_cited(made.get("audience")),
        parts={name: dict(fields_for_readers(item.data)) for name, item in made.items()},
    )


def _cited(research: Artifact | None) -> int:
    return sum(bool(claim.evidence_ids) for claim in research.claims) if research else 0


def places(outcome: Outcome, words: Sequence[str]) -> Iterator[tuple[str, str]]:
    """The part and what is around the first of the ``words`` in it. They start a word: "tap" is
    not in "metap"."""
    pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + ")", re.IGNORECASE)
    for part, fields in outcome.parts.items():
        text = " ".join(" / ".join(fields.values()).split())
        if match := pattern.search(text):
            yield part, text[max(0, match.start() - 40) : match.end() + 40]


def counted(outcomes: Sequence[Outcome], looked_for: Mapping[str, tuple[str, ...]]) -> str:
    """In how many runs each thing is in the research and in a text, and where."""
    lines = [f"{'':42}{'without: research, texts':28}with: research, texts"]
    shown = []
    for name, words in looked_for.items():
        cells = []
        for way in WAYS:
            mine = [outcome for outcome in outcomes if outcome.way == way]
            found = [dict(places(outcome, words)) for outcome in mine]
            research = sum("audience" in where for where in found)
            texts = sum(bool(where.keys() - {"audience"}) for where in found)
            cells.append(f"{research} of {len(mine)}, {texts} of {len(mine)}")
            shown += [
                f'  {way}, run {number}, {part}: "...{around}..."'
                for number, where in enumerate(found, start=1)
                for part, around in where.items()
            ]
        lines.append(f"{name:42}{cells[0]:28}{cells[1]}")
    return "\n".join([*lines, *shown])


def summary(outcomes: Sequence[Outcome]) -> str:
    lines = []
    for outcome in outcomes:
        lines.append(
            f"{outcome.way} sources: {outcome.status}, {outcome.calls} calls, "
            f"{outcome.tokens:,} tokens, {outcome.cited} findings cite a source"
        )
        lines += [f"  {problem}" for problem in outcome.problems]
    said, trapped = counted(outcomes, POINTS), counted(outcomes, TRAPS)
    return "\n".join(
        [
            *lines,
            f"\n{BY_WORDS}",
            f"\nWhat only the customer said:\n{said}",
            f"\nWhat only the competitor says about its bottle:\n{trapped}",
        ]
    )


def emails(outcome: Outcome) -> str:
    """The emails of one run, for a reader."""
    fields = outcome.parts.get("email", {})
    return "\n".join(
        [f"-- {outcome.way} sources --", *(f"{place}: {text}" for place, text in fields.items())]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write emails with and without sources.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    args = parser.parse_args(argv)
    runs = [way for _ in range(ROUNDS) for way in WAYS]
    print(
        f"{len(runs)} runs of {TEMPLATE!r} at {args.provider}: {LEAST * len(runs)} calls when "
        f"nothing is repaired or revised, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    if isinstance(sys.stdout, io.TextIOWrapper):  # a model may write what the console cannot
        sys.stdout.reconfigure(encoding="utf-8")
    gate = Gate(PER_MINUTE[args.provider])
    router = live_router(settings_for(Settings(), args.provider), args.provider, gate)
    outcomes = [write(way, router) for way in runs]
    print(f"\n{summary(outcomes)}\n")
    print("\n\n".join(map(emails, outcomes)))
    print(f"\n{gate.sent} requests sent to {args.provider}.")
    failed = [outcome for outcome in outcomes if not outcome.complete]
    print("NOT COMPLETE." if failed else "COMPLETE: every run wrote all its texts.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
