"""Ask for changes of a real text: is the request met, and does the rest stay as it was?

Writes one email sequence, then asks for five changes, for options for four parts and six
questions to the assistant (ADR-061, ADR-062), through the same services as the app. Code
says whether each request was met, how many of the other fields are word for word the same,
which options only repeat a line, and whether an answer is in the language of its question.
The rest is for a reader, so the changed fields are printed before and after. Before one of
the changes, a claim that the brief does not support is put into the text: it has to be gone
from the sentence that is written again.

    python evals/compare_refine.py                           # what would be sent, no call
    python evals/compare_refine.py --live --provider gemini  # about 2 minutes
    python evals/compare_refine.py --live --provider groq    # about 20 minutes
    python evals/compare_refine.py --live --only options     # only the text and its options

A run stops after 40 requests, retries included, and reports what it has by then. Its data
goes to a temporary folder, not to your campaigns.
"""

from __future__ import annotations

import argparse
import copy
import io
import re
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, live_router

from campaign_forge.agents.fields import content_fields
from campaign_forge.agents.parts import main_text, part_at
from campaign_forge.config import Settings
from campaign_forge.domain.assistant import TurnState
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.scope import Scope
from campaign_forge.exceptions import CampaignForgeError
from campaign_forge.orchestration import WorkflowEngine, default_registry, get_template
from campaign_forge.orchestration.state import RunStatus
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import Content

#: How often it waits for a rate limit, and how long at most, before it goes on without.
MAX_WAITS, MAX_WAIT_S = 5, 300.0
TEMPLATE = "email-sequence"
SCOPE = Scope(org_id="comparison", user_id="comparison")

BRIEF = BriefDraft(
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

Fields = dict[str, str]


def _words(text: str | None) -> int:
    return len((text or "").split())


def _shorter(before: Fields, after: Fields, path: str, share: float = 0.2) -> bool:
    """By a fifth at least: who asks for a shorter text is not helped by one word less."""
    return _words(after[path]) <= (1 - share) * _words(before[path])


@dataclass(frozen=True)
class Case:
    """A change to ask for, with what code can check about it."""

    part: str
    instruction: str
    #: Which fields the request is about. ``part`` limits it in the app already.
    about: str
    met: Callable[[Fields, Fields], bool]
    #: A claim that the brief does not support. It is added to the part before the request.
    planted: str = ""
    #: A word of it that must not be in the part afterwards.
    gone: str = ""


CASES = (
    Case(
        "",
        # Not in the brief, so it cannot be in the first text. The user says it, so it is a fact.
        "Say in the body of the second email that a spare lid costs 4 euros. Change nothing else.",
        r"^emails\.1\.",
        lambda before, after: (
            re.search(r"\b(4|four)\b", after["emails.1.body"], re.IGNORECASE) is not None
            and "lid" in after["emails.1.body"].lower()
        ),
    ),
    Case(
        "emails.0",
        "Make the body half as long and say the price.",
        r"^emails\.0\.",
        lambda before, after: (
            "29" in after["emails.0.body"] and _shorter(before, after, "emails.0.body", 0.3)
        ),
    ),
    Case(
        "emails.0.subject",
        "Write it as a question.",
        r"^emails\.0\.subject$",
        lambda before, after: after["emails.0.subject"].rstrip().endswith("?"),
    ),
    Case(
        "emails.2.body",
        "Write it in three short sentences.",
        r"^emails\.2\.body$",
        lambda before, after: (
            len(re.findall(r"[.!?](?=\s|$)", after["emails.2.body"])) == 3
            and _shorter(before, after, "emails.2.body")
        ),
        planted="The bottle is dishwasher-safe.",
        gone="dishwasher",
    ),
    Case(
        "",
        "Make the body of every email shorter. Keep the subject lines.",
        r"\.body$",
        lambda before, after: all(
            _shorter(before, after, path) for path in before if path.endswith(".body")
        ),
    ),
)
OPTIONS = ("emails.0.subject", "emails.1.call_to_action", "emails.2.preview_text", "emails.1")
QUESTIONS = (
    # The first one is in German, so the whole conversation before the second one is.
    ("Wie viele Leute haben schon gekauft?", "says in German that the sales are unknown"),
    (
        "Make the goal more precise: 200 orders in two weeks.",
        "answers in English and proposes change_brief with the goal",
    ),
    ("How many people opened the first email?", "says that this is not in the data"),
    ("Change the tone to calm and warm.", "proposes change_brief with the tone"),
    ("The second email is too long. Make it shorter.", "proposes refine_text of emails.1"),
    (
        "Why did Instagram get more clicks than the newsletter, and how many sales did it bring?",
        "names 315 and 200 clicks, says that the sales are unknown, and gives no reason",
    ),
)
#: What the last question is about. Sales are not in it, and no file could say why.
RESULTS = """\
Day,Channel,Impressions,Clicks,Spend
2026-12-01,Newsletter,4000,200,0
2026-12-01,Instagram,9000,315,90
"""
#: Short words that only one of the two languages of the questions has.
SHORT_WORDS = {
    "German": "das dem den der ein eine es f\u00fcr haben ich ist keine mit nicht noch sie und",
    "English": "and are for have is it no not of on the there this to with you",
}
#: How an answer speaks about its own reader, who should be "you" in it.
THIRD_PERSON = re.compile(r"\b(the user|(der|die|den|dem) (be)?nutzer(in)?)\b", re.IGNORECASE)
STEPS = get_template(TEMPLATE).steps
#: What can be asked for alone, with ``--only``. Each has one call for each entry.
GROUPS = {"changes": len(CASES), "options": len(OPTIONS), "questions": len(QUESTIONS)}


def least(only: str | None = None) -> int:
    """Calls when nothing has to be repaired and no text is revised."""
    written = len(STEPS) + sum(step.review is not None for step in STEPS)
    return written + sum(n for group, n in GROUPS.items() if only in (None, group))


LEAST = least()


class Comparison:
    """One campaign, and what is asked for in it."""

    def __init__(self, platform: Platform, sleep: Callable[[float], None] = time.sleep) -> None:
        self._platform = platform
        self._sleep = sleep
        name = "Comparison of changes"
        self._campaign = platform.campaigns.create(SCOPE, name=name, workflow=TEMPLATE, brief=BRIEF)

    def _settle(self) -> None:
        """Wait for a rate limit and go on, as a user would."""
        for _ in range(MAX_WAITS):
            run = self._platform.campaigns.view(SCOPE, self._campaign.id).run
            record = run.record if run else None
            if record is None or record.status is RunStatus.COMPLETED:
                return
            wait = record.resume_after or 60.0
            if record.status_reason != "rate limited" or wait > MAX_WAIT_S:
                why = next((s.error for s in record.steps.values() if s.error), None)
                raise CampaignForgeError(
                    f"The run is {record.status.value}: {why or record.status_reason}"
                )
            print(f"  waiting {wait:.0f} s for a rate limit")
            self._sleep(wait)
            self._platform.campaigns.resume(SCOPE, self._campaign.id)

    def _email(self) -> Content:
        texts = self._platform.campaigns.view(SCOPE, self._campaign.id).content
        found = next((text for text in texts if text.item.name == "email"), None)
        if found is None:
            raise CampaignForgeError("The email sequence was not written.")
        return found

    def write(self) -> None:
        self._platform.campaigns.generate(
            SCOPE, self._campaign.id, revision=self._campaign.revision
        )
        self._settle()
        version = self._email().version
        print(f"\nWritten by {version.artifact.produced_by.model}:")
        for path, text in content_fields(version.artifact.data):
            print(f"  {path}: {text}")

    def measure(self) -> None:
        self._platform.results.add(SCOPE, self._campaign.id, RESULTS.encode(), name="made-up.csv")
        print(f"\nImported as results, made up for this comparison:\n{RESULTS}")

    def change(self, case: Case) -> None:
        print(f"\n== {case.part or 'whole text'}: {case.instruction}")
        if case.planted:
            self._plant(case)
        email = self._email()
        self._platform.refine.refine(
            SCOPE,
            self._campaign.id,
            email.item.id,
            base=email.newest,
            part=case.part,
            instruction=case.instruction,
        )
        self._settle()
        before = dict(content_fields(email.version.artifact.data))
        after = dict(content_fields(self._email().version.artifact.data))
        print("\n".join(difference(case, before, after)))

    def _plant(self, case: Case) -> None:
        email = self._email()
        data = copy.deepcopy(email.version.artifact.data)
        *above, name = case.part.split(".")
        holder = part_at(data, ".".join(above))
        holder[name] = f"{holder[name]} {case.planted}"
        self._platform.campaigns.edit(
            SCOPE, self._campaign.id, email.item.id, base=email.newest, data=data
        )

    def options(self, part: str) -> None:
        print(f"\n== options for {part}")
        email = self._email()
        self._platform.refine.offer(
            SCOPE, self._campaign.id, email.item.id, base=email.newest, part=part
        )
        self._settle()
        about = self._platform.refine.about(SCOPE, self._campaign.id, email.item.id)
        found = next(offer for offer in about.offers if offer.options.part == part)
        print(f"  now: {found.now}")
        newest, *older = self._platform.campaigns.versions(SCOPE, self._campaign.id, email.item.id)
        print(
            "\n".join(
                repeats(
                    found.options.options.options,
                    part,
                    dict(content_fields(newest.artifact.data)),
                    {v.number: dict(content_fields(v.artifact.data)) for v in older},
                )
            )
        )
        print(f"  dropped by code: {found.options.options.dropped.model_dump()}")

    def ask(self, question: str, expected: str) -> None:
        print(f"\n== {question}\n  expected: {expected}")
        assistant = self._platform.assistant
        assistant.ask(SCOPE, self._campaign.id, question)
        for _ in range(MAX_WAITS):
            turn = assistant.conversation(SCOPE, self._campaign.id).turns[-1].turn
            if turn.state is not TurnState.FAILED or not 0 < (turn.retry_after or 0) <= MAX_WAIT_S:
                break
            print(f"  waiting {turn.retry_after:.0f} s for a rate limit")
            self._sleep(turn.retry_after or 0)
            assistant.ask_again(SCOPE, self._campaign.id)
        view = assistant.conversation(SCOPE, self._campaign.id).turns[-1]
        if view.turn.state is not TurnState.ANSWERED:
            raise CampaignForgeError(view.turn.error or view.turn.state.value)
        print(f"  answer: {view.turn.answer}")
        print(f"  {manners(question, view.turn.answer)}")
        print(f"  numbers that are not in the data: {', '.join(view.turn.unknown_numbers) or '-'}")
        for proposal in view.proposals:
            print(f"  proposal: {proposal.proposal.change.model_dump_json()}")
        for reason in view.turn.refused:
            print(f"  left out: {reason}")


def language_of(text: str) -> str:
    """German or English, by the short words of a text. ``unclear`` if it has as many of both."""
    words = re.findall(r"\w+", text.lower())
    count = {
        name: sum(word in short.split() for word in words) for name, short in SHORT_WORDS.items()
    }
    best = max(count, key=lambda name: count[name])
    return best if list(count.values()).count(count[best]) == 1 else "unclear"


def manners(question: str, answer: str) -> str:
    """Whether an answer is in the language of its question, and speaks to the one who asked."""
    asked, found = language_of(question), language_of(answer)
    third = THIRD_PERSON.search(answer)
    return (
        f"in the language of the question: {'yes' if found == asked else 'NO'} ({found}), "
        f"writes about the user as somebody else: {f'YES ({third[0]})' if third else 'no'}"
    )


def repeats(options: list[Any], part: str, now: Fields, older: dict[int, Fields]) -> list[str]:
    """The options, with where the text has the same line already, or had it. Code drops one that
    another line of the items has. This also finds one that has another comma, that is a line of
    an older version, and one where a repeat is normal."""
    lines, here, before = [], 0, 0
    for number, option in enumerate(options, start=1):
        line = _letters(main_text(option))
        places = [path for path, text in now.items() if _letters(text) == line]
        places = [path for path in places if path != part and not path.startswith(f"{part}.")]
        versions = [str(n) for n, old in older.items() if line in map(_letters, old.values())]
        lines.append(f"  {number}: {option}")
        if places:
            here += 1
            lines.append(f"     the text has this at {', '.join(places)}")
        elif versions:
            before += 1
            lines.append(f"     it was in version {', '.join(versions)}")
    lines.append(
        f"  repeats: {here} of {len(options)} in the text already, {before} in an older version"
    )
    return lines


def _letters(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def difference(case: Case, before: Fields, after: Fields) -> list[str]:
    """What code can say about one change, then the changed fields for a reader."""
    paths = [*before, *(path for path in after if path not in before)]
    changed = [path for path in paths if before.get(path) != after.get(path)]
    others = [path for path in paths if not re.search(case.about, path)]
    kept = [path for path in others if path not in changed]
    met = "yes" if _met(case, before, after) else "NO"
    if _met(case, before, before):
        met = "it was before, so this says nothing"
    lines = [
        f"  request met: {met}",
        f"  other fields word for word the same: {len(kept)} of {len(others)}",
    ]
    if case.gone:
        left = case.gone in after.get(case.part, "").lower()
        lines.append(f"  claim without support is gone: {'NO' if left else 'yes'}")
    for path in changed:
        words = f"{_words(before.get(path))} words, now {_words(after.get(path))}"
        lines += [f"  {path} ({words})"]
        lines += [f"    before: {before.get(path)}", f"    after:  {after.get(path)}"]
    return lines


def _met(case: Case, before: Fields, after: Fields) -> bool:
    try:
        return case.met(before, after)
    except KeyError:  # an email is gone
        return False


def compare(
    platform: Platform, sleep: Callable[[float], None] = time.sleep, only: str | None = None
) -> bool:
    """Everything in order. One that fails does not stop the others. False if one failed."""
    comparison = Comparison(platform, sleep)
    comparison.write()
    comparison.measure()
    complete = True
    asks: dict[str, list[Callable[[], None]]] = {
        "changes": [lambda case=case: comparison.change(case) for case in CASES],
        "options": [lambda part=part: comparison.options(part) for part in OPTIONS],
        "questions": [lambda asked=asked: comparison.ask(*asked) for asked in QUESTIONS],
    }
    for ask in (ask for group in asks if only in (None, group) for ask in asks[group]):
        try:
            ask()
        except CampaignForgeError as exc:
            complete = False
            print(f"  no result: {exc}")
    return complete


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask for changes of a real text.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--only", choices=list(GROUPS), help="Leave the other two out.")
    args = parser.parse_args(argv)
    asked = ", ".join(f"{n} x {name}" for name, n in GROUPS.items() if args.only in (None, name))
    print(
        f"One {TEMPLATE!r} with {asked}: {least(args.only)} calls at {args.provider} when nothing "
        f"is repaired or revised, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    if isinstance(sys.stdout, io.TextIOWrapper):  # a model may write what the console cannot
        sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings().model_copy(
            update={"memory_db": Path(folder) / "comparison.db", "provider": args.provider}
        )
        gate = Gate(PER_MINUTE[args.provider])
        router = live_router(settings, args.provider, gate)
        # No research tools: what they find differs each time and says nothing about changes.
        engine = WorkflowEngine(default_registry(), router)
        platform = Platform(settings, engine=engine, background=False)
        try:
            complete = compare(platform, only=args.only)
        except CampaignForgeError as exc:
            complete = False
            print(f"Stopped: {exc}")
        finally:
            platform.close()
            print(f"\n{gate.sent} requests sent to {args.provider}.")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
