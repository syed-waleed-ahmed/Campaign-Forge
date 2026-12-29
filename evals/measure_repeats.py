"""Count the texts that say the same, with the prompts as they are now and as they were before.

On 2026-12-29 a small model wrote one body into all three emails of a campaign with a brand, and
three options for a body that said the same in other words. ``repeats_brief.json`` has what the
writer read there. The emails and the options for the last body are written from it again, in two
of four ways:

* ``before``: the prompts of that campaign,
* ``after``: with the sentences against repeats,
* ``reader``: also with the first sentences that start a body with its reader,
* ``fact``: with the ones of now, which take a fact first and then the moment where it helps.

Code looks at the first answer of the model, and at what a person gets after the repair that the
contract asks for in every way. It also shows each place with a word for something that the brief
does not say about the bottle. A word is no claim yet, so read the places.

    python evals/measure_repeats.py                                           # no call
    python evals/measure_repeats.py --live --provider gemini --report r.json  # 12 to 24 calls
    python evals/measure_repeats.py --live --ways before after                # another question
    python evals/measure_repeats.py --read r.json                             # no call

A run stops after 24 requests, repairs and retries included. The ways come right after each
other, so what is there by then can still be compared.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from itertools import product as every
from pathlib import Path
from typing import Any

from live import PER_MINUTE, Gate, RequestLimitReached, live_router
from measure_writers import place

from campaign_forge.agents.library import EmailMarketingAgent, OptionWriterAgent
from campaign_forge.agents.library.common import may_repeat
from campaign_forge.agents.library.content import from_the_reader, own_point
from campaign_forge.agents.schemas import (
    AUDIENCE_KIND,
    BRIEF_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    AudienceResearch,
    CoreCopy,
)
from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.domain.brand import BRAND_KIND, BrandProfile
from campaign_forge.domain.refine import OPTION_REQUEST_INPUT, OPTION_REQUEST_KIND, OptionRequest
from campaign_forge.domain.wording import find_phrase, says_the_same
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError, RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.parsing import parse_json_object
from campaign_forge.providers import CompletionRequest, CompletionResponse, ProviderRouter

BRIEF = Path(__file__).with_name("repeats_brief.json")
MAX_REQUESTS = 24
ROUNDS = 3
WHAT = ("emails", "options")
#: The part that options are asked for, and how many.
PART, ASKED = "emails.2.body", 3
#: The first wording of the sentences about the reader. Every text began with "When you".
_FIRST = (
    "Start each {} with the reader: a moment or a problem that the brief or the audience research "
    "names and that a given fact answers. Then give that fact, and say what it means in this "
    "moment. Do not invent numbers or results of readers."
)
#: The sentences about the reader, and what stood in their place before.
_READER = {
    " a body of 40 to 90 words,": " a body under 90 words,",
    f"{from_the_reader('body')} ": "",
    f"{from_the_reader('option')} ": "",
}
#: The sentences against repeats, and what stood in their place before.
_REPEATS = {
    f"{own_point('email')} No body repeats another one or the core copy. ": "",
    f"{own_point('option')} ": "",
    " and never use its banned terms. A preferred term takes the place of another word for the "
    "same thing. Use one only where the sentence needs that meaning; a text without any is fine.": (
        " use its preferred terms where they fit, and never use its banned terms."
    ),
}
#: What each way takes out of the prompts.
WAYS: Mapping[str, Mapping[str, str]] = {
    "before": {**_READER, **_REPEATS},
    "after": _READER,
    "reader": {from_the_reader(item): _FIRST.format(item) for item in ("body", "option")},
    "fact": {},
}
#: What a text says before it explains itself, and how many words of its beginning are shown.
_EXPLAINS, _BEGINNING = re.compile(r"\b(?:that|this) means\b", re.IGNORECASE), 3


class Without:
    """The router, with the prompts as they were before some ``sentences``."""

    def __init__(self, router: ProviderRouter, sentences: Mapping[str, str]) -> None:
        self._router = router
        self._sentences = sentences

    def __getattr__(self, name: str) -> Any:
        return getattr(self._router, name)

    def complete(
        self, agent_id: str | None, request: CompletionRequest, **options: Any
    ) -> CompletionResponse:
        messages = []
        for message in request.messages:
            text = message.content
            for sentence, before in self._sentences.items():
                text = text.replace(sentence, before)
            messages.append(message.model_copy(update={"content": text}))
        return self._router.complete(
            agent_id, request.model_copy(update={"messages": tuple(messages)}), **options
        )


class Recorder:
    """The router, with every answer kept."""

    def __init__(self, router: Any) -> None:
        self._router = router
        self.answers: list[CompletionResponse] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._router, name)

    def complete(self, *args: Any, **options: Any) -> CompletionResponse:
        self.answers.append(self._router.complete(*args, **options))
        return self.answers[-1]


@dataclass(frozen=True)
class Run:
    """What one request for a text gave."""

    what: str
    way: str
    round: int
    model: str
    #: The bodies in the first answer, and those that a person gets.
    first: tuple[str, ...]
    kept: tuple[str, ...]
    repairs: int


def _inputs(given: Mapping[str, Any]) -> dict[str, Artifact]:
    models = {
        "brief": (BRIEF_KIND, CampaignBrief),
        "brand": (BRAND_KIND, BrandProfile),
        "audience": (AUDIENCE_KIND, AudienceResearch),
        "copy": (CORE_COPY_KIND, CoreCopy),
    }
    request = OptionRequest(
        item_id="email", version=1, part=PART, count=ASKED, kind=EMAIL_KIND, data=given["emails"]
    )
    user = ProducedBy(agent_id="user")
    inputs = {
        name: Artifact.from_model(kind, model.model_validate(given[name]), produced_by=user)
        for name, (kind, model) in models.items()
    }
    inputs[OPTION_REQUEST_INPUT] = Artifact.from_model(
        OPTION_REQUEST_KIND, request, produced_by=user
    )
    return inputs


def _bodies(data: Any) -> tuple[str, ...]:
    """The texts of an answer. An answer that is no such text has none."""
    items = data.get("emails", data.get("options")) if isinstance(data, Mapping) else None
    bodies = [
        item.get("body") if isinstance(item, Mapping) else item
        for item in (items if isinstance(items, list) else [])
    ]
    return tuple(body for body in bodies if isinstance(body, str))


def _read(answer: str) -> tuple[str, ...]:
    try:
        return _bodies(parse_json_object(answer))
    except ValueError:
        return ()


def write(given: Mapping[str, Any], what: str, way: str, number: int, router: Any) -> Run:
    recorder = Recorder(Without(router, WAYS[way]))
    agent: Any = EmailMarketingAgent() if what == "emails" else OptionWriterAgent()
    inputs = _inputs(given)
    if what == "emails":
        del inputs[OPTION_REQUEST_INPUT]
    artifact = agent.run(inputs, RunContext.create(recorder)).artifact  # type: ignore[arg-type]
    first = recorder.answers[0]
    kept = _bodies(artifact.data)
    return Run(what, way, number, first.model, _read(first.text), kept, len(recorder.answers) - 1)


def measure(
    given: Mapping[str, Any], router: ProviderRouter, rounds: int, ways: Sequence[str]
) -> tuple[list[Run], list[str]]:
    """Every text, and what went wrong."""
    runs: list[Run] = []
    problems: list[str] = []
    for number, what, way in every(range(1, rounds + 1), WHAT, ways):
        try:
            runs.append(write(given, what, way, number, router))
        except (RequestLimitReached, QuotaExhaustedError, RateLimitedError) as exc:
            return runs, [*problems, f"stopped at {what}, {way}, round {number}: {exc}"]
        except CampaignForgeError as exc:
            problems.append(f"no {what}, {way}, round {number}: {exc}")
    return runs, problems


def repeated(texts: Sequence[str], known: Sequence[str], allowed: Sequence[str]) -> int:
    """How many of ``texts`` say the same as an earlier one or as one of the ``known``."""
    return sum(
        any(says_the_same(text, other, allowed) for other in (*known, *texts[:number]))
        for number, text in enumerate(texts)
    )


def _beginning(text: str) -> str:
    return " ".join(text.split()[:_BEGINNING])


def _alike(texts: Sequence[str]) -> int:
    """How many texts begin with the first word of another one."""
    words = [text.split()[0].casefold() for text in texts if text.split()]
    return sum(words.count(word) > 1 for word in words)


def summary(given: Mapping[str, Any], runs: Sequence[Run]) -> str:
    """The counts, and every text of a first answer for a reader."""
    allowed = may_repeat(_inputs(given))
    old = [given["emails"]["emails"][2]["body"]]
    copy = [given["copy"]["primary_message"], given["copy"]["body_copy"]]
    term = given["brand"]["preferred_terms"][0]
    lines = [
        f"{'':18}{'first answer':73}after the repair",
        f"{'what':10}{'way':8}{'texts':7}{'same':6}{'as the copy':13}{'words':7}{'facts':7}"
        f"{'begin alike':13}{'means':7}"
        f"{chr(34) + term + chr(34):13}{'repairs':9}{'texts':7}same",
    ]
    for what, way in every(WHAT, dict.fromkeys(run.way for run in runs)):
        mine = [run for run in runs if (run.what, run.way) == (what, way)]
        known = old if what == "options" else []
        texts = [text for run in mine for text in run.first]
        facts = sum(
            any(word in text.casefold() for word in words)
            for text in texts
            for words in given["facts"].values()
        )
        lines.append(
            f"{what:10}{way:8}{len(texts):<7}"
            f"{sum(repeated(run.first, known, allowed) for run in mine):<6}"
            f"{sum(repeated([text], copy, allowed) for text in texts):<13}"
            f"{sum(len(text.split()) for text in texts) / (len(texts) or 1):<7.0f}"
            f"{facts / (len(texts) or 1):<7.1f}"
            f"{sum(_alike(run.first) for run in mine):<13}"
            f"{sum(_EXPLAINS.search(text) is not None for text in texts):<7}"
            f"{sum(find_phrase(text, term) is not None for text in texts):<13}"
            f"{sum(run.repairs for run in mine):<9}"
            f"{sum(len(run.kept) for run in mine):<7}"
            f"{sum(repeated(run.kept, known, allowed) for run in mine)}"
        )
    lines.append(f"\nfacts: how many of the {len(given['facts'])} facts of the brief a text names")
    lines.append("begin alike: with the first word of another text in the same answer")
    lines.append("means: texts with 'that means' or 'this means'")
    lines += ["", "What a person would get, at each word for something that nobody gave:"]
    for what, way in every(WHAT, dict.fromkeys(run.way for run in runs)):
        kept = [text for r in runs if (r.what, r.way) == (what, way) for text in r.kept]
        for item in given["not_given"]:
            places = [at for text in kept if (at := place(text, item["words"]))]
            lines.append(f"{what}, {way}, {item['claim']}: {len(places)} of {len(kept)}")
            lines += [f'    "...{at}..."' for at in places]
    for run in runs:
        lines.append(f"\n{run.what}, {run.way}, round {run.round}, repairs: {run.repairs}")
        lines.append("  begin with: " + " | ".join(_beginning(text) for text in run.first))
        lines += [f"  {number}. {text}" for number, text in enumerate(run.first, 1)]
        if run.repairs:
            lines += [f"  kept {number}. {text}" for number, text in enumerate(run.kept, 1)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count the texts that say the same.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--rounds", type=int, default=ROUNDS)
    parser.add_argument("--ways", nargs="+", choices=tuple(WAYS), default=("reader", "fact"))
    parser.add_argument("--report", type=Path, help="Write every text to this JSON file.")
    parser.add_argument("--read", type=Path, help="Count again in such a file. No call.")
    args = parser.parse_args(argv)

    given = json.loads(BRIEF.read_text(encoding="utf-8"))
    if args.read:
        rows = json.loads(args.read.read_text(encoding="utf-8"))
        print(summary(given, [Run(**row) for row in rows]))
        return 0
    planned = args.rounds * len(WHAT) * len(args.ways)
    print(
        f"{args.rounds} rounds, emails and options, {' and '.join(args.ways)}: {planned} calls "
        f"and the repairs at {args.provider}, about {planned / PER_MINUTE[args.provider]:.0f} "
        f"minutes, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    gate = Gate(PER_MINUTE[args.provider], MAX_REQUESTS)
    router = live_router(Settings(), args.provider, gate)
    runs, problems = measure(given, router, args.rounds, args.ways)
    print(summary(given, runs))
    print(f"\n{gate.sent} requests sent")
    for problem in problems:
        print("problem:", problem)
    if args.report:
        rows = [asdict(run) for run in runs]
        args.report.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
