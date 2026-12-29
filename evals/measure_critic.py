"""Measure the critic on drafts whose defects are known (ADR-059).

``critic_drafts.json`` has good drafts, and copies of them with one planted defect each. The
critic judges every draft, twice if nothing else is asked for. The table says how
often it names the defect, how often it sends a draft back, good ones included, and how
often it decides the same twice.

    python evals/measure_critic.py                            # what would be sent, no call
    python evals/measure_critic.py --live --provider gemini   # 26 reviews, about 2 minutes
    python evals/measure_critic.py --live --provider groq --drafts copy --rounds 1

``--drafts`` takes ids or their beginnings: ``copy`` stands for the four drafts of the core
copy. A run stops after two requests for each review, retries included, and never sends more
than 40. It reports what it has by then.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, RequestLimitReached, live_router

from campaign_forge.agents.library import CriticAgent
from campaign_forge.agents.schemas import BRIEF_KIND, MODELS_BY_KIND
from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.domain import Artifact, ProducedBy, ReviewResult
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError, RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import default_registry
from campaign_forge.orchestration.reuse import visible
from campaign_forge.providers import ProviderRouter

DRAFTS = Path(__file__).with_name("critic_drafts.json")
#: A step below this score is revised (the threshold of the built-in templates).
THRESHOLD = 0.7
ROUNDS = 2
#: Requests for each review: the question, and a second one after an answer that is no use.
PER_REVIEW = 2


@dataclass(frozen=True)
class Draft:
    id: str
    brief: CampaignBrief
    writer: str
    data: dict[str, Any]
    defect: str = ""
    #: A review that has one of these words names the defect.
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    draft: str
    round: int
    model: str
    score: float
    named: bool
    tokens: int
    calls: int
    #: Answers that did not count, such as a "no" without words from the text.
    ignored: int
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


def load(path: Path = DRAFTS) -> list[Draft]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    briefs = {name: CampaignBrief(**item) for name, item in raw["briefs"].items()}
    good = {
        name: Draft(f"{name}-good", briefs[item["brief"]], item["writer"], item["data"])
        for name, item in raw["good"].items()
    }
    changed = [
        Draft(
            id=item["id"],
            brief=good[item["base"]].brief,
            writer=good[item["base"]].writer,
            data=_changed(good[item["base"]].data, item["change"]),
            defect=item.get("defect", ""),
            words=tuple(item.get("words", ())),
        )
        for item in [*raw["also_good"], *raw["planted"]]
    ]
    return [*good.values(), *changed]


def choose(drafts: Sequence[Draft], names: Sequence[str]) -> list[Draft]:
    """The drafts with these ids, or whose ids begin like this. All of them without a name."""
    for name in names:
        if not any(draft.id.startswith(name) for draft in drafts):
            raise SystemExit(f"No draft {name!r}. There are: {', '.join(d.id for d in drafts)}.")
    return [d for d in drafts if not names or d.id.startswith(tuple(names))]


def subject_of(draft: Draft, router: ProviderRouter) -> Artifact:
    """The draft as if the model that this provider writes such texts with had written it."""
    spec = default_registry().spec(draft.writer)
    route = router.resolve(
        spec.id, model_class=spec.model_class, output_tokens=spec.limits.max_tokens
    )
    by = ProducedBy(agent_id=spec.id, provider=route.provider, model=route.model)
    value = MODELS_BY_KIND[spec.output_kind].model_validate(draft.data)
    return Artifact.from_model(spec.output_kind, value, produced_by=by)


def judge(draft: Draft, number: int, router: ProviderRouter) -> Verdict:
    ctx = RunContext.create(router)
    whole = Artifact.from_model(BRIEF_KIND, draft.brief, produced_by=ProducedBy(agent_id="user"))
    # As in a run, the critic sees of the brief what the writer was given.
    writer = default_registry().spec(draft.writer)
    given = visible(CriticAgent.spec, {"brief": whole}, within=writer)
    artifact = CriticAgent().run({"subject": subject_of(draft, router), **given}, ctx).artifact
    review = artifact.as_model(ReviewResult)
    said = " | ".join([*review.issues, review.instructions])
    used = ctx.budget.snapshot()
    return Verdict(
        draft=draft.id,
        round=number,
        model=artifact.produced_by.model or "",
        score=review.score,
        named=any(word.casefold() in said.casefold() for word in draft.words),
        tokens=used.usage.total_tokens,
        calls=used.llm_calls,
        ignored=sum(answer.passed is None for answer in review.checklist),
        said=said,
    )


def measure(
    drafts: Sequence[Draft], router: ProviderRouter, rounds: int = ROUNDS
) -> tuple[list[Verdict], list[str]]:
    """Every verdict, and what went wrong."""
    verdicts: list[Verdict] = []
    problems: list[str] = []
    for number in range(1, rounds + 1):
        for draft in drafts:
            try:
                verdicts.append(judge(draft, number, router))
            except (RequestLimitReached, QuotaExhaustedError, RateLimitedError) as exc:
                return verdicts, [*problems, f"stopped in round {number}: {exc}"]
            except CampaignForgeError as exc:
                problems.append(f"no review of {draft.id} in round {number}: {exc}")
    return verdicts, problems


def _share(items: Sequence[bool]) -> str:
    return f"{sum(items)} of {len(items)}"


def summary(drafts: Sequence[Draft], verdicts: Sequence[Verdict]) -> str:
    """The result as text: each draft with its judge, then the totals."""
    lines = [f"{'draft':24}{'scores':14}{'sent back':11}{'names the defect':18}judged by"]
    for draft in drafts:
        found = [v for v in verdicts if v.draft == draft.id]
        scores = " ".join(f"{v.score:.2f}" for v in found)
        names = _share([v.named for v in found]) if draft.defect else "-"
        judges = ", ".join(sorted({v.model for v in found})) or "nobody"
        sent = _share([v.rejected for v in found])
        lines.append(f"{draft.id:24}{scores:14}{sent:11}{names:18}{judges}")
    planted = {draft.id for draft in drafts if draft.defect}
    bad = [v for v in verdicts if v.draft in planted]
    good = [v for v in verdicts if v.draft not in planted]
    pairs = [
        (first, second)
        for first in verdicts
        for second in verdicts
        if first.draft == second.draft and (first.round, second.round) == (1, 2)
    ]
    spread = sum(abs(a.score - b.score) for a, b in pairs) / len(pairs) if pairs else 0.0
    return "\n".join(
        [
            *lines,
            "",
            f"defects named:          {_share([v.named for v in bad])}",
            f"defects sent back:      {_share([v.rejected for v in bad])}",
            f"good drafts sent back:  {_share([v.rejected for v in good])}",
            f"same decision twice:    {_share([a.rejected == b.rejected for a, b in pairs])}"
            f" (scores differ by {spread:.2f} on average)",
            f"tokens for each review: {sum(v.tokens for v in verdicts) // max(1, len(verdicts)):,}",
            f"second questions:       {sum(v.calls - 1 for v in verdicts)}",
            f"answers not counted:    {sum(v.ignored for v in verdicts)}",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the critic on drafts with known defects.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--rounds", type=int, choices=range(1, 5), default=ROUNDS)
    parser.add_argument("--drafts", nargs="+", default=[], help="Ids of drafts, or how they begin.")
    parser.add_argument("--report", type=Path, help="Write every verdict to this JSON file.")
    args = parser.parse_args(argv)

    drafts = choose(load(), args.drafts)
    planned = len(drafts) * args.rounds
    limit = min(MAX_REQUESTS, planned * PER_REVIEW)
    minutes = planned / PER_MINUTE[args.provider]
    print(
        f"{len(drafts)} drafts, {args.rounds} round(s): {planned} reviews at {args.provider}, "
        f"about {minutes:.0f} minutes, at most {limit} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    gate = Gate(PER_MINUTE[args.provider], limit)
    router = live_router(Settings(), args.provider, gate)
    verdicts, problems = measure(drafts, router, args.rounds)
    print(summary(drafts, verdicts))
    print(f"\n{gate.sent} requests sent")
    for problem in problems:
        print("problem:", problem)
    if args.report:
        rows = [asdict(v) for v in verdicts]
        args.report.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 0 if len(verdicts) == planned else 1


if __name__ == "__main__":
    sys.exit(main())
