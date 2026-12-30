"""What ``repeat_campaigns.py`` keeps between two starts, and the report about it.

There is one JSON file for each provider. It is written after every request and after every
campaign, always as a whole, so a start that is killed leaves the last complete state.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from campaign_forge.orchestration.store import replace_file
from campaign_forge.services.lab import CaseResult

#: A campaign of the plan: the id of its brief, and which repetition it is.
Place = tuple[str, int]


class Begun(BaseModel):
    """A campaign that is not finished. Its run is in the folder ``runs``."""

    brief: str
    repetition: int
    run_id: str
    #: How many starts of the script have worked on it.
    starts: int = 0


class Campaign(BaseModel):
    """A finished campaign, also a failed one."""

    brief: str
    repetition: int
    run_id: str
    finished: datetime
    #: Written in one start. If not, steps may have been asked for twice, and the time has gaps.
    in_one_go: bool
    #: What the last start sent for it, with every request that was repeated.
    requests: int
    result: CaseResult


class Series(BaseModel):
    """Campaigns that were all written with the same setup, so they can be compared."""

    started: datetime
    setup: dict[str, str]
    simulated: bool = False
    briefs: list[str]
    repetitions: int
    begun: Begun | None = None
    campaigns: list[Campaign] = Field(default_factory=list)

    def missing(self) -> list[Place]:
        """What the plan still needs. Every brief gets its next turn before one gets two."""
        done = {(c.brief, c.repetition) for c in self.campaigns}
        plan = [(b, n) for n in range(1, self.repetitions + 1) for b in self.briefs]
        return [place for place in plan if place not in done]


class State(BaseModel):
    version: Literal[1] = 1
    #: Requests on each day of the provider, retries included. Requests in each hour (UTC) for a
    #: provider whose quota covers the last 24 hours.
    calls: dict[str, int] = Field(default_factory=dict)
    series: list[Series] = Field(default_factory=list)


class Ledger:
    """The state and its file. Every change goes through :meth:`change`."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.state = read(path) if path.exists() else State()

    @contextmanager
    def change(self) -> Iterator[State]:
        with self._lock:
            yield self.state
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_suffix(".part")
            part.write_text(self.state.model_dump_json(indent=2) + "\n", encoding="utf-8")
            replace_file(str(part), self.path)


def read(path: Path) -> State:
    try:
        return State.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise SystemExit(
            f"{path} cannot be read, and it was left as it is. Move it away to begin again.\n{exc}"
        ) from exc


def differences(before: dict[str, str], after: dict[str, str]) -> str:
    """What is another one in the second setup, in words."""
    return "; ".join(
        f"{name}: {before.get(name, 'none')} -> {after.get(name, 'none')}"
        for name in {**before, **after}
        if before.get(name) != after.get(name)
    )


# --------------------------------------------------------------------------- #
# The report
# --------------------------------------------------------------------------- #
def report(states: Iterable[State], now: datetime) -> str:
    """Every series as Markdown: ranges, failures, and what is missing."""
    every = [series for state in states for series in state.series]
    every.sort(key=lambda series: series.started, reverse=True)
    parts = [
        "# Repeated live campaigns",
        f"Written by `evals/repeat_campaigns.py` on {now:%Y-%m-%d %H:%M} UTC. A range is the "
        "lowest and the highest value that was seen. The next campaign can be outside of it.",
        *(_series(series) for series in every),
    ]
    return "\n\n".join(parts if every else [*parts, "There are no results yet."]) + "\n"


def _series(series: Series) -> str:
    done, setup = series.campaigns, series.setup
    passed = sum(c.result.passed for c in done)
    begun = series.begun and (series.begun.brief, series.begun.repetition)
    missing = [
        f"`{brief}` {n}{' (begun)' if (brief, n) == begun else ''}" for brief, n in series.missing()
    ]
    models = sorted({model for c in done for model in c.result.models_used})
    title = f"## {setup['provider']}, {setup['workflow']}, from {series.started:%Y-%m-%d %H:%M} UTC"
    lines = [f"{title}\n"]
    if series.simulated:
        lines.append("**Simulated.** No model answered, so this is no measurement.\n")
    lines += [
        f"- Campaigns: {len(done)}, of which {passed} passed and {len(done) - passed} failed. "
        f"The plan is {len(series.briefs)} briefs x {series.repetitions} repetitions.",
        f"- Missing: {', '.join(missing) or 'none'}.",
        f"- Answered by: {', '.join(models) or 'nobody yet'}.",
        f"- Setup: {'; '.join(f'{name} {value}' for name, value in setup.items())}.",
    ]
    if not done:
        return "\n".join(lines)
    lines += ["", *_measured(done)]
    lines += ["", *_by_brief(series)]
    if failed := _failed_checks(done):
        lines += ["", *failed]
    return "\n".join([*lines, "", *_each(done)])


def _measured(done: Sequence[Campaign]) -> list[str]:
    early = [c for c in done if not c.result.completed]
    later = [c for c in done if c.result.completed and not c.in_one_go]
    whole = [c for c in done if c.result.completed and c.in_one_go]
    every = [c.result for c in done]
    reviews = [r.review_score for r in every if r.review_score is not None]
    checks = [sum(c.passed for c in r.checks) / len(r.checks) for r in every if r.checks]
    rows: list[tuple[str, Sequence[float], Callable[[float], str]]] = [
        ("Review score of the critic, 0 to 1", reviews, "{:.2f}".format),
        ("Checks that passed", checks, "{:.0%}".format),
        ("Warnings", [len(r.warnings) for r in every], _number),
        ("Retries", [r.retries for r in every], _number),
        ("Calls", [c.result.llm_calls for c in whole], _number),
        ("Requests, with the repeated ones", [c.requests for c in whole], _number),
        ("Tokens", [c.result.tokens for c in whole], _number),
        ("Time in seconds", [c.result.duration_s for c in whole], _number),
    ]
    lines = [
        "| Measured | Campaigns | Median | Range |",
        "| --- | --- | --- | --- |",
        *(
            f"| {name} | {len(values)} | {show(median(values)) if values else '-'} | "
            f"{_range(values, show)} |"
            for name, values, show in rows
        ),
    ]
    if early:
        names = ", ".join(f"`{c.brief}` {c.repetition}" for c in early)
        lines += [
            "",
            f"{len(early)} of the campaigns did not run to the end: {names}. They count as "
            "failed. Their calls, requests, tokens and time are left out: they are not what a "
            "whole campaign takes.",
        ]
    if later:
        lines += [
            "",
            f"{len(later)} of the campaigns stopped and went on in a later start. "
            "Their calls, requests, tokens and time are left out: steps may have run twice.",
        ]
    return [*lines, "", "The time includes every wait for a limit of the provider."]


def _by_brief(series: Series) -> list[str]:
    lines = [
        "| Brief | Passed | Review score, median and range | Warnings, range |",
        "| --- | --- | --- | --- |",
    ]
    for brief in dict.fromkeys(c.brief for c in series.campaigns):
        results = [c.result for c in series.campaigns if c.brief == brief]
        scores = [r.review_score for r in results if r.review_score is not None]
        shown = f"{median(scores):.2f}, {_range(scores, '{:.2f}'.format)}" if scores else "-"
        lines.append(
            f"| `{brief}` | {sum(r.passed for r in results)} of {len(results)} | {shown} | "
            f"{_range([len(r.warnings) for r in results], _number)} |"
        )
    return lines


def _failed_checks(done: Sequence[Campaign]) -> list[str]:
    found = Counter(
        (check.name, check.critical) for c in done for check in c.result.checks if not check.passed
    )
    if not found:
        return []
    return [
        "| Check that did not pass | Decides if a campaign passes | Campaigns |",
        "| --- | --- | --- |",
        *(
            f"| `{name}` | {'yes' if critical else 'no'} | {times} of {len(done)} |"
            for (name, critical), times in sorted(found.items(), key=lambda one: (-one[1], one[0]))
        ),
    ]


def _each(done: Sequence[Campaign]) -> list[str]:
    lines = [
        "| Finished, UTC | Brief | Result | Review | Calls | Tokens | Seconds | Problem |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in done:
        r = c.result
        review = "-" if r.review_score is None else f"{r.review_score:.2f}"
        problem = " ".join(r.problem().replace("|", "/").split())[:120]
        lines.append(
            f"| {c.finished:%Y-%m-%d %H:%M} | `{c.brief}` {c.repetition} | "
            f"{'pass' if r.passed else 'FAIL'} | {review} | {r.llm_calls} | {r.tokens:,} | "
            f"{f'{r.duration_s:.0f}' if c.in_one_go else 'continued'} | {problem} |"
        )
    return lines


def _number(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() or value >= 100 else f"{value:,.1f}"


def _range(values: Sequence[float], show: Callable[[float], str]) -> str:
    if not values:
        return "-"
    low, high = show(min(values)), show(max(values))
    return low if low == high else f"{low} - {high}"
