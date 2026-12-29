"""Measure what an enforced JSON Schema changes: second questions, failures and tokens.

Eight agents with large contracts answer the same prompts twice in plain JSON mode and twice
with the schema enforced by the provider (ADR-060). What they read from other agents comes
from the offline responder, so every call is one that is measured.

    python evals/measure_structured.py                          # what would be sent, no call
    python evals/measure_structured.py --live --provider gemini # 32 calls or more, 4 minutes
    python evals/measure_structured.py --live --provider groq   # about 40 minutes

A run stops after 40 requests, repairs and retries included, and reports what it has by then.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from live import MAX_REQUESTS, PER_MINUTE, Gate, RequestLimitReached, live_router

from campaign_forge.agents.schemas import BRIEF_KIND
from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.core.events import Event, EventType
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.domain.review import PREVIOUS_DRAFT_INPUT
from campaign_forge.exceptions import CampaignForgeError, QuotaExhaustedError, RateLimitedError
from campaign_forge.orchestration import default_registry, get_template
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.providers import ProviderRouter
from campaign_forge.services.lab import load_dataset

AGENTS = (
    "audience_research",
    "market_research",
    "marketing_strategist",
    "keyword_research",
    "ad_copy",
    "social_media",
    "email_marketing",
    "landing_page",
)
ROUNDS = 2
WAYS = {"json": False, "schema": True}


@dataclass(frozen=True)
class Result:
    agent: str
    way: str
    round: int
    ok: bool
    #: Second questions: after an answer that broke the contract, or that was cut off.
    repairs: int
    tokens: int
    seconds: float
    #: Answers that the provider held to the schema, of all answers.
    enforced: int
    answers: int
    #: Requests beyond one for each answer: retries, and schemas that were refused.
    extra_requests: int
    problem: str = ""


def upstream() -> dict[str, Artifact]:
    """One artifact of each kind that the agents read, from the offline responder."""
    brief = load_dataset("corpus")[1][0].brief
    record = simulated_engine().start(get_template("full-campaign"), {"brief": brief}).record
    found = {artifact.kind: artifact for artifact in record.artifacts.values()}
    found[BRIEF_KIND] = Artifact.from_model(
        BRIEF_KIND, brief, produced_by=ProducedBy(agent_id="user")
    )
    return found


def ask(
    agent: str, way: str, number: int, artifacts: Mapping[str, Artifact], router: ProviderRouter
) -> Result:
    registry = default_registry()
    spec = registry.spec(agent)
    inputs = {
        item.name: artifacts[item.kind]
        for item in spec.inputs
        if item.kind in artifacts and item.name not in ("feedback", PREVIOUS_DRAFT_INPUT)
    }
    ctx = RunContext.create(router)
    calls: list[Event] = []
    ctx.events.subscribe(
        lambda event: calls.append(event) if event.type is EventType.LLM_CALL_FINISHED else None
    )
    problem = ""
    try:
        registry.create(agent).run(inputs, ctx)
    except (QuotaExhaustedError, RateLimitedError):
        raise
    except CampaignForgeError as exc:
        problem = str(exc)
    used = ctx.budget.snapshot()
    return Result(
        agent=agent,
        way=way,
        round=number,
        ok=not problem,
        repairs=used.repairs,
        tokens=used.usage.total_tokens,
        seconds=round(sum(float(call.data["latency_s"]) for call in calls), 1),
        enforced=sum(bool(call.data["schema_enforced"]) for call in calls),
        answers=len(calls),
        extra_requests=sum(int(call.data["attempts"]) - 1 for call in calls),
        problem=problem,
    )


def measure(
    routers: Mapping[str, ProviderRouter], agents: Sequence[str], rounds: int = ROUNDS
) -> tuple[list[Result], str]:
    """Every result, and why it stopped early ("" when it did not)."""
    artifacts = upstream()
    results: list[Result] = []
    for number in range(1, rounds + 1):
        for agent in agents:
            for way, router in routers.items():
                try:
                    results.append(ask(agent, way, number, artifacts, router))
                except (RequestLimitReached, QuotaExhaustedError, RateLimitedError) as exc:
                    return results, f"stopped in round {number} at {agent}, {way}: {exc}"
    return results, ""


def summary(results: Sequence[Result]) -> str:
    lines = [f"{'agent':22}{'way':8}{'repairs':9}{'failed':8}{'tokens':9}schema enforced"]
    for agent in dict.fromkeys(r.agent for r in results):
        for way in WAYS:
            mine = [r for r in results if r.agent == agent and r.way == way]
            lines.append(_row(agent, way, mine))
    lines.append("")
    lines.extend(_row("all", way, [r for r in results if r.way == way]) for way in WAYS)
    return "\n".join(lines)


def _row(label: str, way: str, results: Sequence[Result]) -> str:
    failed = sum(not r.ok for r in results)
    enforced = f"{sum(r.enforced for r in results)} of {sum(r.answers for r in results)}"
    return (
        f"{label:22}{way:8}{sum(r.repairs for r in results):<9}{failed:<8}"
        f"{sum(r.tokens for r in results):<9,}{enforced}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure repairs with and without a schema.")
    parser.add_argument("--live", action="store_true", help="Send the requests.")
    parser.add_argument("--provider", choices=sorted(PER_MINUTE), default="gemini")
    parser.add_argument("--report", type=Path, help="Write every result to this JSON file.")
    args = parser.parse_args(argv)

    planned = len(AGENTS) * len(WAYS) * ROUNDS
    print(
        f"{len(AGENTS)} agents, {len(WAYS)} ways, {ROUNDS} rounds: {planned} calls and the "
        f"repairs at {args.provider}, about {planned / PER_MINUTE[args.provider]:.0f} minutes "
        f"or more, at most {MAX_REQUESTS} requests."
    )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    settings, gate = Settings(), Gate(PER_MINUTE[args.provider])
    routers = {
        way: live_router(settings.model_copy(update={"strict_schema": strict}), args.provider, gate)
        for way, strict in WAYS.items()
    }
    results, stopped = measure(routers, AGENTS)
    print(summary(results))
    print(f"\n{gate.sent} requests sent")
    for result in results:
        if result.problem:
            print(f"failed: {result.agent}, {result.way}, round {result.round}: {result.problem}")
    if stopped:
        print(stopped)
    if args.report:
        rows = [asdict(r) for r in results]
        args.report.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
