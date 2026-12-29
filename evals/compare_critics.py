"""Compare the two critics on the same drafts: yes/no questions and scores from 1 to 5.

``critic_drafts.json`` has three good drafts and six copies of them with one planted defect
each. Both critics judge every draft twice. The table says how often each one names the
defect, how often it sends a draft back, good ones included, and how much the second answer
differs from the first (ADR-059).

    python evals/compare_critics.py                          # what would be sent, no call
    python evals/compare_critics.py --live --provider gemini # about 36 calls, 4 minutes
    python evals/compare_critics.py --live --provider groq   # about 40 minutes

A run stops after 40 requests, retries included, and reports what it has by then.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, RequestLimitReached, live_router

from campaign_forge.agents.library import CriticAgent, ScoringCriticAgent
from campaign_forge.agents.schemas import BRIEF_KIND, MODELS_BY_KIND
from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.domain import Artifact, ProducedBy, ReviewResult
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError, RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import default_registry
from campaign_forge.providers import ProviderRouter

DRAFTS = Path(__file__).with_name("critic_drafts.json")
#: A step below this score is revised (the threshold of the built-in templates).
THRESHOLD = 0.7
ROUNDS = 2
WAYS: dict[str, Callable[[], Any]] = {"checklist": CriticAgent, "scores": ScoringCriticAgent}


@dataclass(frozen=True)
class Draft:
    id: str
    writer: str
    data: dict[str, Any]
    defect: str = ""
    #: A review that has one of these words names the defect.
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    draft: str
    way: str
    round: int
    model: str
    score: float
    named: bool
    tokens: int
    calls: int
    said: str

    @property
    def rejected(self) -> bool:
        return self.score < THRESHOLD


def _changed(data: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """``data`` with the values at paths such as ``emails.1.body`` replaced."""
    result = copy.deepcopy(data)
    for path, value in change.items():
        *parents, last = path.split(".")
        node: Any = result
        for key in parents:
            node = node[int(key)] if isinstance(node, list) else node[key]
        node[last] = value
    return result


def load(path: Path = DRAFTS) -> tuple[CampaignBrief, list[Draft]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    good = {
        name: Draft(id=f"{name}-good", writer=item["writer"], data=item["data"])
        for name, item in raw["good"].items()
    }
    planted = [
        Draft(
            id=item["id"],
            writer=good[item["base"]].writer,
            data=_changed(good[item["base"]].data, item["change"]),
            defect=item["defect"],
            words=tuple(item["words"]),
        )
        for item in raw["planted"]
    ]
    return CampaignBrief(**raw["brief"]), [*good.values(), *planted]


def subject_of(draft: Draft, router: ProviderRouter) -> Artifact:
    """The draft as if the model that this provider writes such texts with had written it."""
    spec = default_registry().spec(draft.writer)
    route = router.resolve(
        spec.id, model_class=spec.model_class, output_tokens=spec.limits.max_tokens
    )
    by = ProducedBy(agent_id=spec.id, provider=route.provider, model=route.model)
    value = MODELS_BY_KIND[spec.output_kind].model_validate(draft.data)
    return Artifact.from_model(spec.output_kind, value, produced_by=by)


def judge(
    draft: Draft, way: str, number: int, brief: CampaignBrief, router: ProviderRouter
) -> Verdict:
    ctx = RunContext.create(router)
    inputs = {
        "subject": subject_of(draft, router),
        "brief": Artifact.from_model(BRIEF_KIND, brief, produced_by=ProducedBy(agent_id="user")),
    }
    artifact = WAYS[way]().run(inputs, ctx).artifact
    review = artifact.as_model(ReviewResult)
    said = " | ".join([*review.issues, review.instructions])
    used = ctx.budget.snapshot()
    return Verdict(
        draft=draft.id,
        way=way,
        round=number,
        model=artifact.produced_by.model or "",
        score=review.score,
        named=any(word.casefold() in said.casefold() for word in draft.words),
        tokens=used.usage.total_tokens,
        calls=used.llm_calls,
        said=said,
    )


def compare(
    brief: CampaignBrief, drafts: Sequence[Draft], router: ProviderRouter, rounds: int = ROUNDS
) -> tuple[list[Verdict], list[str]]:
    """Every verdict, and what went wrong. Whole rounds first, so a stop leaves pairs."""
    verdicts: list[Verdict] = []
    problems: list[str] = []
    for number in range(1, rounds + 1):
        for draft in drafts:
            for way in WAYS:
                try:
                    verdicts.append(judge(draft, way, number, brief, router))
                except (RequestLimitReached, QuotaExhaustedError, RateLimitedError) as exc:
                    return verdicts, [*problems, f"stopped in round {number}: {exc}"]
                except CampaignForgeError as exc:
                    problems.append(f"{way} on {draft.id}, round {number}: {exc}")
    return verdicts, problems


def _share(items: Sequence[bool]) -> str:
    return f"{sum(items)} of {len(items)}"


def summary(drafts: Sequence[Draft], verdicts: Sequence[Verdict]) -> str:
    """The comparison as text: each draft, then each way in total."""
    lines = [f"{'draft':24}{'way':11}{'scores':14}{'sent back':11}names the defect"]
    totals = []
    for draft in drafts:
        for way in WAYS:
            found = [v for v in verdicts if v.draft == draft.id and v.way == way]
            scores = " ".join(f"{v.score:.2f}" for v in found)
            names = _share([v.named for v in found]) if draft.defect else "-"
            sent = _share([v.rejected for v in found])
            lines.append(f"{draft.id:24}{way:11}{scores:14}{sent:11}{names}")
    planted = {draft.id for draft in drafts if draft.defect}
    for way in WAYS:
        mine = [v for v in verdicts if v.way == way]
        bad = [v for v in mine if v.draft in planted]
        good = [v for v in mine if v.draft not in planted]
        pairs = [
            (first, second)
            for first in mine
            for second in mine
            if first.draft == second.draft and (first.round, second.round) == (1, 2)
        ]
        spread = sum(abs(a.score - b.score) for a, b in pairs) / len(pairs) if pairs else 0.0
        totals.append(
            f"\n{way}\n"
            f"  defects named:          {_share([v.named for v in bad])}\n"
            f"  defects sent back:      {_share([v.rejected for v in bad])}\n"
            f"  good drafts sent back:  {_share([v.rejected for v in good])}\n"
            f"  same decision twice:    {_share([a.rejected == b.rejected for a, b in pairs])}"
            f" (scores differ by {spread:.2f} on average)\n"
            f"  tokens for each review: {sum(v.tokens for v in mine) // max(1, len(mine)):,}\n"
            f"  extra calls (repairs):  {sum(v.calls - 1 for v in mine)}"
        )
    return "\n".join([*lines, *totals])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the two critics on the same drafts.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--report", type=Path, help="Write every verdict to this JSON file.")
    args = parser.parse_args(argv)

    brief, drafts = load()
    planned = len(drafts) * len(WAYS) * ROUNDS
    minutes = planned / PER_MINUTE[args.provider]
    print(
        f"{len(drafts)} drafts, {len(WAYS)} critics, {ROUNDS} rounds: {planned} calls at "
        f"{args.provider}, about {minutes:.0f} minutes, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    gate = Gate(PER_MINUTE[args.provider])
    verdicts, problems = compare(brief, drafts, live_router(Settings(), args.provider, gate))
    print(summary(drafts, verdicts))
    judges = ", ".join(sorted({v.model for v in verdicts}))
    print(f"\n{gate.sent} requests sent; judged by {judges or 'nobody'}")
    for problem in problems:
        print("problem:", problem)
    if args.report:
        rows = [asdict(v) for v in verdicts]
        args.report.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 0 if len(verdicts) == planned else 1


if __name__ == "__main__":
    sys.exit(main())
