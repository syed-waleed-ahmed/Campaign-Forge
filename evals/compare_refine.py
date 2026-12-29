"""Ask for changes of a real text: is the request met, and does the rest stay as it was?

Writes one email sequence, then asks for four changes, for options twice and three questions
to the assistant (ADR-061, ADR-062), through the same services as the app. Code says whether
each request was met and how many of the other fields are word for word the same. The rest
is for a reader, so the changed fields are printed before and after.

    python evals/compare_refine.py           # what would be sent, no call
    python evals/compare_refine.py --live    # with the provider of your settings

The script stops after 40 requests and reports what it has by then. ``CF_PROVIDER`` chooses
another provider. Its data goes to a temporary folder, not to your campaigns.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from campaign_forge.agents.fields import content_fields
from campaign_forge.config import Settings
from campaign_forge.domain.assistant import TurnState
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.scope import Scope
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError
from campaign_forge.orchestration import WorkflowEngine, default_registry, get_template
from campaign_forge.orchestration.state import RunStatus
from campaign_forge.providers import CompletionResponse, ProviderRouter
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import Content

#: Requests one run of the script may send.
MAX_REQUESTS = 40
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


def _words(fields: Fields, end: str) -> int:
    return sum(len(text.split()) for path, text in fields.items() if path.endswith(end))


def _warranty(text: str) -> bool:
    return re.search(r"\b(2|two)[- ]years?\b", text, re.IGNORECASE) is not None


@dataclass(frozen=True)
class Case:
    """A change to ask for, with what code can check about it."""

    part: str
    instruction: str
    #: Which fields the request is about. ``part`` limits it in the app already.
    about: str
    met: Callable[[Fields, Fields], bool]


CASES = (
    Case(
        "",
        "Mention the 2-year warranty in the body of the second email. Change nothing else.",
        r"^emails\.1\.",
        lambda before, after: _warranty(after["emails.1.body"]),
    ),
    Case(
        "emails.0",
        "Make the body half as long and say the price.",
        r"^emails\.0\.",
        lambda before, after: (
            "29" in after["emails.0.body"]
            and _words(after, "emails.0.body") <= 0.7 * _words(before, "emails.0.body")
        ),
    ),
    Case(
        "emails.0.subject",
        "Write it as a question.",
        r"^emails\.0\.subject$",
        lambda before, after: after["emails.0.subject"].rstrip().endswith("?"),
    ),
    Case(
        "",
        "Make the body of every email shorter. Keep the subject lines.",
        r"\.body$",
        lambda before, after: _words(after, ".body") < _words(before, ".body"),
    ),
)
OPTIONS = ("emails.0.subject", "emails.1.call_to_action")
QUESTIONS = (
    ("How many people opened the first email?", "says that this is not in the data"),
    ("Change the tone to calm and warm.", "proposes change_brief with the tone"),
    ("The second email is too long. Make it shorter.", "proposes refine_text of emails.1"),
)
#: Calls when nothing has to be repaired and no text is revised.
STEPS = get_template(TEMPLATE).steps
LEAST = (
    len(STEPS)
    + sum(step.review is not None for step in STEPS)
    + len(CASES)
    + len(OPTIONS)
    + len(QUESTIONS)
)


class CountedRouter(ProviderRouter):
    """Sends no request after the last allowed one."""

    sent = 0

    def complete(self, *args: Any, **kwargs: Any) -> CompletionResponse:
        if self.sent >= MAX_REQUESTS:
            raise QuotaExhaustedError(f"The script has used its {MAX_REQUESTS} requests.")
        self.sent += 1
        return super().complete(*args, **kwargs)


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
                raise CampaignForgeError(
                    f"The run is {record.status.value} ({record.status_reason or 'no reason'})."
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

    def change(self, case: Case) -> None:
        print(f"\n== {case.part or 'whole text'}: {case.instruction}")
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
        for number, option in enumerate(found.options.options.options, start=1):
            print(f"  {number}: {option}")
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
        print(f"  {view.turn.state.value}: {view.turn.answer or view.turn.error}")
        print(f"  numbers that are not in the data: {', '.join(view.turn.unknown_numbers) or '-'}")
        for proposal in view.proposals:
            print(f"  proposal: {proposal.proposal.change.model_dump_json()}")
        for reason in view.turn.refused:
            print(f"  left out: {reason}")


def difference(case: Case, before: Fields, after: Fields) -> list[str]:
    """What code can say about one change, then the changed fields for a reader."""
    paths = [*before, *(path for path in after if path not in before)]
    changed = [path for path in paths if before.get(path) != after.get(path)]
    others = [path for path in paths if not re.search(case.about, path)]
    kept = [path for path in others if path not in changed]
    try:
        met = case.met(before, after)
    except KeyError:  # an email is gone
        met = False
    lines = [
        f"  request met: {'yes' if met else 'NO'}",
        f"  other fields word for word the same: {len(kept)} of {len(others)}",
    ]
    for path in changed:
        lines += [f"  {path}", f"    before: {before.get(path)}", f"    after:  {after.get(path)}"]
    return lines


def compare(platform: Platform, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Everything in order. One that fails does not stop the others. False if one failed."""
    comparison = Comparison(platform, sleep)
    comparison.write()
    complete = True
    for ask in (
        *(lambda case=case: comparison.change(case) for case in CASES),
        *(lambda part=part: comparison.options(part) for part in OPTIONS),
        *(lambda asked=asked: comparison.ask(*asked) for asked in QUESTIONS),
    ):
        try:
            ask()
        except CampaignForgeError as exc:
            complete = False
            print(f"  no result: {exc}")
    return complete


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask for changes of a real text.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    args = parser.parse_args(argv)
    print(
        f"{len(CASES)} changes, {len(OPTIONS)} sets of options and {len(QUESTIONS)} questions "
        f"about one {TEMPLATE!r}: {LEAST} calls when nothing is repaired or revised, at most "
        f"{MAX_REQUESTS}."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    if isinstance(sys.stdout, io.TextIOWrapper):  # a model may write what the console cannot
        sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        # No fallback and no retries: one model writes everything, and a call is one request.
        settings = Settings().model_copy(
            update={
                "memory_db": Path(folder) / "comparison.db",
                "fallback_providers": "",
                "max_retries": 0,
            }
        )
        router = CountedRouter(settings)
        # No research tools: what they find differs each time and says nothing about changes.
        engine = WorkflowEngine(default_registry(), router)
        platform = Platform(settings, engine=engine, background=False)
        try:
            complete = compare(platform)
        except CampaignForgeError as exc:
            complete = False
            print(f"Stopped: {exc}")
        finally:
            platform.close()
            print(f"\n{router.sent} requests sent to {router.global_provider}.")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
