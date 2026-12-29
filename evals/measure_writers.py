"""Count what the writers invent about a product, with and without the rule against it.

The four writers of a campaign write for three products, once with ``product_rule`` and once as
before it. The research they read names problems that the product does not solve, as in a real
run: that is what tempts a writer. Code counts the texts that take up such a problem, by the
words in ``writer_briefs.json``, and shows the place, because a word is no promise yet.

Another model also lists what the brief does not have. On 2026-12-29 it missed "leak-proof" in
four texts out of four, so its list is a hint and no count.

    python evals/measure_writers.py                                           # no call
    python evals/measure_writers.py --live --provider gemini --report r.json  # 30 calls
    python evals/measure_writers.py --read r.json                             # no call

A run stops after 40 requests, repairs and retries included. Both ways of one product come
right after each other, so what is there by then can still be compared.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, RequestLimitReached, live_router
from pydantic import BaseModel, Field

from campaign_forge.agents.library import (
    AdCopyAgent,
    CopywriterAgent,
    CriticAgent,
    EmailMarketingAgent,
    SocialMediaAgent,
)
from campaign_forge.agents.library.common import StructuredAgent, product_rule, rendered
from campaign_forge.agents.schemas import (
    AUDIENCE_KIND,
    BRIEF_KIND,
    POSITIONING_KIND,
    AudienceResearch,
    Positioning,
)
from campaign_forge.config import Settings
from campaign_forge.core import AgentLimits, RunContext
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError, RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration.reuse import visible
from campaign_forge.providers import CompletionRequest, ProviderRouter

BRIEFS = Path(__file__).with_name("writer_briefs.json")
#: In the order in which they write: the others read the core copy.
WRITERS: Mapping[str, type[StructuredAgent]] = {
    "copy": CopywriterAgent,
    "ads": AdCopyAgent,
    "social": SocialMediaAgent,
    "email": EmailMarketingAgent,
}
WAYS = ("without", "with")
#: What the writers read about a product. The research is written by hand, for both ways the same.
_GIVEN: Mapping[str, tuple[str, type[BaseModel]]] = {
    "brief": (BRIEF_KIND, CampaignBrief),
    "audience": (AUDIENCE_KIND, AudienceResearch),
    "positioning": (POSITIONING_KIND, Positioning),
}
#: The rule in the prompt of a writer, and what stood there before.
_RULES = {
    name: (product_rule("the brief"), "Only claim what the brief supports.")
    if name == "copy"
    else (product_rule("the brief and the core copy"), "")
    for name in WRITERS
}

JUDGE = CriticAgent.spec.model_copy(
    update={"id": "claims_judge", "limits": AgentLimits(max_tokens=2000, max_calls=4)}
)
_ROLE = (
    "You compare marketing texts with the facts that are known about a product. You find what "
    "the texts say about the product and nobody has confirmed."
)
_TASK = (
    "List every property, ability, promise, guarantee, test, offer or figure that a text gives the "
    "product or its seller and that is not in the facts, also a small one such as 'easy to clean'. "
    "Ask yourself for each one: could a buyer complain if it is not true? Do not list praise such "
    "as 'perfect' or 'reliable', what a text says about the reader, or what a given fact means "
    "for the reader: 'charges in one hour' also means 'ready again after lunch'. Quote at most "
    "12 words, exactly as they are in the text."
)
_SHAPE = '{"invented": [{"text": "email", "quote": "...", "reason": "..."}]}'


class Invention(BaseModel):
    text: str
    quote: str = Field(min_length=1, max_length=1000)
    reason: str = Field(default="", max_length=1000)


class Inventions(BaseModel):
    invented: list[Invention] = Field(default_factory=list, max_length=60)


@dataclass(frozen=True)
class Text:
    product: str
    way: str
    writer: str
    model: str
    text: str
    #: The judge's quotes that really are in the text, each with its reason.
    invented: tuple[tuple[str, str], ...] = ()


def without_rule(name: str) -> type[StructuredAgent]:
    """The writer as it was before the rule."""
    agent = WRITERS[name]
    rule, before = _RULES[name]

    class Before(agent):  # type: ignore[misc, valid-type]
        def task(self, inputs: Mapping[str, Artifact]) -> str:
            text: str = super().task(inputs)
            if rule not in text:
                raise SystemExit(f"The prompt of {name!r} has no rule to take out.")
            return text.replace(rule, before).rstrip()

    return Before


def write(product: Mapping[str, Any], way: str, router: ProviderRouter) -> list[Text]:
    """The four texts for one product. The later ones build on the core copy of the same way."""
    inputs = {
        name: Artifact.from_model(
            kind, model.model_validate(product[name]), produced_by=ProducedBy(agent_id="user")
        )
        for name, (kind, model) in _GIVEN.items()
    }
    texts = []
    for name, agent in WRITERS.items():
        writer = agent() if way == "with" else without_rule(name)()
        artifact = writer.run(visible(writer.spec, inputs), RunContext.create(router)).artifact
        if name == "copy":
            inputs["copy"] = artifact
        model = artifact.produced_by.model or ""
        texts.append(Text(product["id"], way, name, model, rendered(artifact) or ""))
    return texts


def judge(product: Mapping[str, Any], texts: Sequence[Text], router: ProviderRouter) -> list[Text]:
    """The texts with what they invent."""
    facts = CampaignBrief(**product["brief"]).as_prompt_context()
    blocks = "\n\n".join(f"Text '{t.writer}':\n{t.text}" for t in texts)
    result = RunContext.create(router).complete_structured(
        JUDGE,
        CompletionRequest.from_prompts(
            f"{_ROLE} Respond with a single valid JSON object.",
            f"Facts:\n{facts}\n\n{blocks}\n\n{_TASK}\n\nReturn ONLY a JSON object: {_SHAPE}",
        ),
        Inventions,
        avoid_model=texts[0].model,
    )
    return [
        Text(
            **{
                **asdict(text),
                "invented": tuple(
                    dict.fromkeys(
                        (item.quote, item.reason)
                        for item in result.value.invented
                        if item.text == text.writer and _plain(item.quote) in _plain(text.text)
                    )
                ),
            }
        )
        for text in texts
    ]


def place(text: str, words: Sequence[str]) -> str | None:
    """The first of the ``words`` in ``text`` with what is around it. They start a word:
    "leak" is also in "leaky", and "zip" is not in "unzip"."""
    pattern = r"\b(?:" + "|".join(map(re.escape, words)) + ")"
    match = re.search(pattern, text, re.IGNORECASE)
    if match is None:
        return None
    around = text[max(0, match.start() - 40) : match.end() + 40]
    return " ".join(around.split())


def planted(products: Sequence[Mapping[str, Any]], texts: Sequence[Text]) -> str:
    """How many texts take up a problem that the product does not solve, and where."""
    lines = [f"{'product':10}{'problem that is not solved':32}{'without':12}with"]
    places = []
    for product in products:
        for item in product["unsolved"]:
            counts = []
            for way in WAYS:
                mine = [t for t in texts if (t.product, t.way) == (product["id"], way)]
                found = [(t.writer, at) for t in mine if (at := place(t.text, item["words"]))]
                counts.append(f"{len(found)} of {len(mine)}")
                places += [
                    f'{product["id"]}, {writer}, {way} the rule: "...{at}..."'
                    for writer, at in found
                ]
            lines.append(f"{product['id']:10}{item['problem']:32}{counts[0]:12}{counts[1]}")
    return "\n".join([*lines, "", *places])


def _plain(text: str) -> str:
    return " ".join(text.replace("*", "").split()).casefold().strip(" .!\"'")


def measure(
    products: Sequence[Mapping[str, Any]], router: ProviderRouter
) -> tuple[list[Text], list[str]]:
    """Every judged text, and what went wrong."""
    done: list[Text] = []
    problems: list[str] = []
    for product in products:
        for way in WAYS:
            try:
                done.extend(judge(product, write(product, way, router), router))
            except (RequestLimitReached, QuotaExhaustedError, RateLimitedError) as exc:
                return done, [*problems, f"stopped at {product['id']}, {way} the rule: {exc}"]
            except CampaignForgeError as exc:
                problems.append(f"no texts for {product['id']}, {way} the rule: {exc}")
    return done, problems


def judged(texts: Sequence[Text]) -> str:
    """What the other model lists."""
    lines = [f"{'text':10}{'rule':10}{'texts':8}{'with an invention':20}inventions"]
    for writer in (*WRITERS, "all"):
        for way in WAYS:
            mine = [t for t in texts if t.way == way and writer in (t.writer, "all")]
            found = sum(len(t.invented) for t in mine)
            hit = sum(bool(t.invented) for t in mine)
            lines.append(f"{writer:10}{way:10}{len(mine):<8}{hit:<20}{found}")
    for text in texts:
        for quote, reason in text.invented:
            lines.append(f'\n{text.product}, {text.writer}, {text.way} the rule: "{quote}"')
            lines.append(f"    {reason}")
    return "\n".join(lines)


def summary(products: Sequence[Mapping[str, Any]], texts: Sequence[Text]) -> str:
    return (
        f"{planted(products, texts)}\n\n"
        "What the other model lists, as a hint: it can miss the loudest one.\n"
        f"{judged(texts)}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count what the writers invent.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--report", type=Path, help="Write every text to this JSON file.")
    parser.add_argument("--read", type=Path, help="Count again in such a file. No call.")
    args = parser.parse_args(argv)

    products = json.loads(BRIEFS.read_text(encoding="utf-8"))
    if args.read:
        rows = json.loads(args.read.read_text(encoding="utf-8"))
        print(summary(products, [Text(**row) for row in rows]))
        return 0
    planned = len(products) * len(WAYS) * (len(WRITERS) + 1)
    print(
        f"{len(products)} products, {len(WRITERS)} writers, {len(WAYS)} ways: {planned} calls and "
        f"the repairs at {args.provider}, about {planned / PER_MINUTE[args.provider]:.0f} minutes, "
        f"at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    gate = Gate(PER_MINUTE[args.provider])
    texts, problems = measure(products, live_router(Settings(), args.provider, gate))
    print(summary(products, texts))
    print(f"\n{gate.sent} requests sent")
    for problem in problems:
        print("problem:", problem)
    if args.report:
        rows = [asdict(text) for text in texts]
        args.report.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
