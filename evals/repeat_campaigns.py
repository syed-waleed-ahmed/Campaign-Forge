"""Write the same campaigns several times with a real model, over several days if need be.

One run says little about a model: the next one can be better or worse. This script runs a
workflow on three briefs, three times each, and reports the median and the range of what the
Evaluation Lab measures. A free quota is too small for that in one go, so every start goes on
where the last one stopped.

    python evals/repeat_campaigns.py --provider gemini          # what it would do, no call
    python evals/repeat_campaigns.py --provider gemini --live   # at most 40 requests
    python evals/repeat_campaigns.py --provider cloudflare --model @cf/openai/gpt-oss-120b --live
    python evals/repeat_campaigns.py --report                   # the report again, no call

State, runs and report are in ``outputs/benchmarks``, which is not in git. Only one start at a
time works in a folder. A campaign that fails counts as failed, but not if the provider was
unavailable: then the next start goes on with it. If the setup changes, that is the models, the
prompts or the program, a new series begins and the old one stays as it is. So let the program
alone until a series is complete, or run this in a worktree of its own, with ``--folder`` for a
place that stays when the worktree goes.

It never changes to another provider, and it uses only providers with a free tier. A key from an
account without billing cannot cost anything (docs/FREE_TIER_POLICY.md).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import ceil
from pathlib import Path
from statistics import median
from typing import Any

from live import MAX_REQUESTS, PER_MINUTE, Gate, RequestLimitReached, live_router
from repeat_state import Begun, Campaign, Ledger, Series, State, differences, read, report

import campaign_forge
from campaign_forge.config import Settings, isolated_settings
from campaign_forge.evaluation.offline import OfflineSearch, offline_responder
from campaign_forge.exceptions import (
    CampaignForgeError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RunNotFoundError,
)
from campaign_forge.orchestration import (
    JsonFileRunStore,
    RunRecord,
    RunResult,
    RunStatus,
    WorkflowDefinition,
    WorkflowEngine,
    default_registry,
    get_template,
    new_run_id,
)
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.providers.profiles import get_profile
from campaign_forge.services.lab import (
    LabCase,
    case_inputs,
    class_models,
    load_dataset,
    run_case,
    score_run,
)
from campaign_forge.services.locks import RunLocks
from campaign_forge.tools import ToolBox, build_toolbox

PACKAGE = Path(campaign_forge.__file__).parent
FOLDER = Path(__file__).resolve().parents[1] / "outputs" / "benchmarks"
WORKFLOW = "full-campaign"
#: Two ordinary briefs of the corpus and a long one, with three or four channels each.
BRIEFS = ("baseline-ecommerce", "baseline-b2b-saas", "long-description")
REPETITIONS = 3
#: How often a campaign waits for a limit of one minute and goes on.
WAITS = 5
#: Requests of a real campaign for each one of a simulated one, which needs no repair and no
#: revision. The recorded campaigns took 18 to 21, the simulated ones take 14.
REPAIRS = 4 / 3
#: A step that failed with one of these says nothing about the model.
NOT_AVAILABLE = {ProviderUnavailableError.__name__, ProviderTimeoutError.__name__}


@dataclass(frozen=True)
class Allowance:
    """What a free plan gives, with room left for other work on the same account."""

    per_minute: float
    per_day: int
    #: The hour in UTC at which the quota of a day starts again. ``None``: it covers the last
    #: 24 hours instead.
    reset: int | None


#: docs/FREE_TIER_POLICY.md has the quotas of Gemini and Groq with their sources, and the
#: numbers here stay below them. Cloudflare counts Neurons and not requests, and how many
#: requests its Neurons of a day are depends on the model: 12 a minute and 100 a day are caps
#: of this script. Midnight in California is 7:00 UTC in summer and 8:00 in winter. The day of
#: Gemini begins at 8:00 here all year, so in summer an hour after the one of Google: requests
#: of that hour count for the new day there and for the old one here.
ALLOWANCES = {
    "gemini": Allowance(PER_MINUTE["gemini"], 400, 8),
    "cloudflare": Allowance(12.0, 100, 0),
    "groq": Allowance(PER_MINUTE["groq"], 40, None),
    # Nothing is sent: to try out this script, and for its tests.
    "fake": Allowance(1e9, 1_000, 0),
}


class Calls:
    """Runs before every request: keeps the pace and the limit, and notes the request."""

    def __init__(
        self,
        limit: int,
        allowance: Allowance,
        ledger: Ledger,
        now: Callable[[], datetime],
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit, self._allowance, self._ledger, self._now = limit, allowance, ledger, now
        self._sleep, self._clock = sleep, clock
        self._gate = Gate(allowance.per_minute, limit, sleep=self._wait, clock=clock)
        #: The seconds that requests have waited for their turn, and since when one waits now.
        self._waited = 0.0
        self._since: float | None = None
        self._lock = threading.Lock()
        self._stopped = False
        #: A request was not sent, because the limit of this start was reached.
        self.refused = False

    @property
    def left(self) -> int:
        return self._limit - self.sent

    @property
    def sent(self) -> int:
        return self._gate.sent

    def clock(self) -> float:
        """The time for the limits of a step and of a campaign.

        It stands still while a request waits for its turn: the pace is the one of this script,
        and at one request a minute a step would run out of its time without being slow.
        """
        with self._lock:
            return (self._clock() if self._since is None else self._since) - self._waited

    def _wait(self, seconds: float) -> None:
        with self._lock:
            self._since = began = self._clock()
        try:
            self._sleep(seconds)
        finally:
            with self._lock:
                self._waited += self._clock() - began
                self._since = None

    def stop(self) -> None:
        """Refuse every request from now on. The steps of a start that was interrupted go on."""
        with self._lock:
            self._stopped = True

    def __call__(self, request: Any = None) -> None:
        if not self._stopped:
            try:
                self._gate(request)
            except RequestLimitReached:
                self.refused = True
                raise
        with self._lock:  # no request is noted after stop() has returned
            if self._stopped:
                raise RequestLimitReached("the start was interrupted")
            with self._ledger.change() as state:
                slot = slot_of(self._allowance, self._now())
                state.calls[slot] = state.calls.get(slot, 0) + 1


class Pausing:
    """The router. At the limit of this start the campaign pauses, as it does without quota."""

    def __init__(self, router: ProviderRouter) -> None:
        self._router = router

    def __getattr__(self, name: str) -> Any:
        return getattr(self._router, name)

    def complete(self, *args: Any, **options: Any) -> Any:
        try:
            return self._router.complete(*args, **options)
        except RequestLimitReached as exc:
            raise QuotaExhaustedError(str(exc), provider=self._router.global_provider) from exc


# --------------------------------------------------------------------------- #
# Days
# --------------------------------------------------------------------------- #
def day_of(allowance: Allowance, now: datetime) -> str:
    """The day of the provider that ``now`` belongs to."""
    return (now - timedelta(hours=allowance.reset or 0)).date().isoformat()


def next_day(allowance: Allowance, now: datetime) -> datetime:
    """When :func:`day_of` changes."""
    start = now.replace(hour=allowance.reset or 0, minute=0, second=0, microsecond=0)
    return start if start > now else start + timedelta(days=1)


def slot_of(allowance: Allowance, now: datetime) -> str:
    """Where a request is noted: the day of the provider, or the hour if it has no reset hour."""
    return day_of(allowance, now) if allowance.reset is not None else f"{now:%Y-%m-%dT%H}"


def _over(slot: str) -> datetime:
    """When every request of an hour is older than 24 hours."""
    whole_day = "T" not in slot  # a state can have days from the time before hours were noted
    begins = datetime.fromisoformat(slot).replace(tzinfo=timezone.utc)
    return begins + timedelta(hours=48 if whole_day else 25)


def used_of(allowance: Allowance, calls: Mapping[str, int], now: datetime) -> int:
    """The requests that count for the limit of a day at ``now``.

    Without a reset hour these are the hours that reach into the last 24 hours. That is up to
    an hour more than the provider counts, and never less.
    """
    if allowance.reset is not None:
        return calls.get(day_of(allowance, now), 0)
    return sum(count for slot, count in calls.items() if _over(slot) > now)


def room_again(
    allowance: Allowance, calls: Mapping[str, int], now: datetime, per_day: int, needed: int
) -> datetime:
    """The first moment at which ``needed`` requests fit into the limit of a day again."""
    if allowance.reset is not None:
        return next_day(allowance, now)
    counted = sorted((_over(slot), count) for slot, count in calls.items() if _over(slot) > now)
    used = sum(count for _, count in counted)
    for over, count in counted:
        used -= count
        if per_day - used >= needed:
            return over
    return now


def free_again(allowance: Allowance, now: datetime, hint: float | None) -> datetime:
    """When a quota that is used up is there again.

    A provider may ask to wait for a minute only: that frees room for one call, and a
    campaign would stop again (ADR-032).
    """
    whole = now + timedelta(days=1) if allowance.reset is None else next_day(allowance, now)
    return max(whole, now + timedelta(seconds=hint or 0))


def when(moment: datetime) -> str:
    here = moment.astimezone()
    return f"{here:%Y-%m-%d %H:%M} on this computer ({moment:%Y-%m-%d %H:%M} UTC)"


# --------------------------------------------------------------------------- #
# The setup
# --------------------------------------------------------------------------- #
def settings_for(settings: Settings, provider: str, model: str | None) -> Settings:
    """The defaults of the app with the key of one provider.

    Nothing else counts from the environment: an override or a fallback there could send a step
    to another provider, and two starts with different ones would not measure the same.
    """
    profile = get_profile(provider)
    names = [name for name in (profile.api_key_field, profile.account_id_field) if name]
    chosen: dict[str, Any] = {name: getattr(settings, name) for name in names}
    if model:
        chosen["model"] = model
    return isolated_settings(provider=provider, **chosen)


def engine_for(
    provider: str, model: str | None, calls: Calls, folder: Path
) -> tuple[WorkflowEngine, ToolBox]:
    if provider == "fake":

        def respond(request: CompletionRequest) -> str:
            calls()
            return offline_responder(request)

        router = ProviderRouter(isolated_settings(provider="fake"))
        router.add_provider("fake", FakeProvider(respond))
        tools = ToolBox([OfflineSearch()])
    else:
        settings = settings_for(Settings(), provider, model)
        router = live_router(settings, provider, calls, retries=4)  # as many as in the app
        tools = build_toolbox(settings)
    store = JsonFileRunStore(folder / "runs")
    engine = WorkflowEngine(
        default_registry(), Pausing(router), store=store, tools=tools, clock=calls.clock
    )
    return engine, tools


def commit() -> str:
    """The commit that last changed the program. A change of a document is no other setup."""
    command = ["git", "log", "-1", "--format=%h", "--", "."]
    try:
        found = subprocess.run(command, cwd=PACKAGE, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return found.stdout.strip() or "unknown"


def digest_of_program() -> str:
    """Of the files of the package, so a change that is not committed counts too."""
    digest = hashlib.sha256()
    for path in sorted(PACKAGE.rglob("*")):
        place = path.relative_to(PACKAGE)
        if path.suffix in (".py", ".json") and place.parts[0] != "web_dist":
            digest.update(place.as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()[:12]


def setup_of(engine: WorkflowEngine, definition: WorkflowDefinition) -> dict[str, str]:
    """Everything that must be the same in all campaigns of a series."""
    agents = {step.agent for step in definition.steps}
    agents |= {step.review.critic for step in definition.steps if step.review}
    prompts = {agent: engine.registry.spec(agent).prompt_version for agent in sorted(agents)}
    return {
        "provider": engine.router.global_provider,
        "workflow": f"{definition.id}@{definition.version}",
        **{f"model ({name})": model for name, model in class_models(engine).items()},
        "commit": commit(),
        "files": digest_of_program(),
        "prompts": ", ".join(f"{agent} {version}" for agent, version in prompts.items()),
    }


# --------------------------------------------------------------------------- #
# Running
# --------------------------------------------------------------------------- #
@dataclass
class Job:
    """One start of the script."""

    engine: WorkflowEngine
    definition: WorkflowDefinition
    cases: Mapping[str, LabCase]
    series: Series
    ledger: Ledger
    calls: Calls
    allowance: Allowance
    max_calls: int
    per_day: int
    #: The limit of the day is reached before the one of this start.
    by_day: bool
    now: Callable[[], datetime]
    say: Callable[[str], None] = print

    def run(self) -> bool:
        """Write what is missing until it is done or a limit is reached. Whether it is done."""
        while (begun := self.series.begun) or self.series.missing():
            if begun is None:
                brief, repetition = self.series.missing()[0]
                needed = most_calls(self.series, self.definition, self.cases[brief])
                if self.calls.left < needed:
                    self.say(
                        f"\nThe next campaign may take {needed} requests, and this start has "
                        f"{self.calls.left} left. {self._limit(needed)}"
                    )
                    return False
                begun = Begun(brief=brief, repetition=repetition, run_id=new_run_id())
            if not self._write(begun):
                return False
        self.say("\nCOMPLETE: every campaign of the plan is there.")
        return True

    def _write(self, begun: Begun) -> bool:
        """Write or go on with one campaign. ``False`` if it is not finished."""
        with self.ledger.change():
            begun.starts += 1
            self.series.begun = begun
        name = f"{begun.brief} {begun.repetition}"
        self.say(f"{name}: {'goes on' if begun.starts > 1 else 'begins'} ({begun.run_id})")
        started, sent = time.perf_counter(), self.calls.sent
        record = self._settle(begun)
        seconds = time.perf_counter() - started
        budget = (record.status_reason or "").startswith("budget")
        if record.status is RunStatus.PAUSED and not budget:
            self._explain(record)
            return False
        if lost := not_available(record):
            if record.status is RunStatus.COMPLETED:  # only steps that can be left out
                with self.ledger.change():
                    self.series.begun = None
                self.say("The campaign is not counted. The next start writes it again.")
            else:
                self.say("The campaign is not finished. The next start goes on with it.")
            provider, why = self.engine.router.global_provider, record.steps[lost[0]].error
            self.say(
                f"\n{provider} WAS NOT AVAILABLE ({', '.join(lost)}), which says nothing about "
                f"the model. Go on when it works again. {why}"
            )
            return False
        result = score_run(
            self.cases[begun.brief], record, record.status is RunStatus.COMPLETED, seconds
        )
        if not result.tokens and result.models_used:
            # It stays begun: a new one would use its requests and end in the same way.
            self.say(
                f"\nNOT COUNTED: {self.engine.router.global_provider} answered, but it reported "
                "no tokens, so what a campaign costs cannot be measured with it. Every campaign "
                "would end like this one, so the series stops here."
            )
            return False
        if not result.tokens:
            # No model said anything: a wrong key or a wrong model id.
            with self.ledger.change():
                self.series.begun = None
            why = next((s.error for s in record.steps.values() if s.error), result.problem())
            self.say(f"\nNOT COUNTED: no request got an answer, so this measures nothing. {why}")
            return False
        with self.ledger.change():
            self.series.begun = None
            self.series.campaigns.append(
                Campaign(
                    brief=begun.brief,
                    repetition=begun.repetition,
                    run_id=begun.run_id,
                    finished=self.now(),
                    in_one_go=begun.starts == 1,
                    requests=self.calls.sent - sent,
                    result=result,
                )
            )
        self.say(
            f"{name}: {'pass' if result.passed else 'FAIL'}, {result.llm_calls} calls, "
            f"{result.tokens:,} tokens, {seconds:.0f} s"
            + (f". {result.problem()}" if not result.passed else "")
        )
        return True

    def _settle(self, begun: Begun) -> RunRecord:
        """Run it until it is over or has to wait for longer than some minutes."""
        try:
            record = self.engine.get(begun.run_id)
        except RunNotFoundError:
            inputs = case_inputs(self.definition, self.cases[begun.brief])
            result = self.engine.start(self.definition, inputs, run_id=begun.run_id)
        else:
            waits = record.status is RunStatus.FAILED and not_available(record)
            if record.status in (RunStatus.COMPLETED, RunStatus.FAILED) and not waits:
                return record  # It was over, and the script was killed before it noted that.
            result = self.engine.resume(begun.run_id)
        settled: RunResult = self.engine.run_until_settled(result, max_resumes=WAITS)
        return settled.record

    def _limit(self, needed: int = 0) -> str:
        """Which limit it is, and what helps."""
        if needed > self.max_calls:
            return f"Allow at least {needed} with --max-calls."
        if needed > self.per_day:
            return f"Allow at least {needed} with --max-calls-per-day."
        if self.by_day:
            noted, some = self.ledger.state.calls, max(needed, 1)
            again = when(room_again(self.allowance, noted, self.now(), self.per_day, some))
            if self.allowance.reset is None:
                limit = f"The limit is {self.per_day} in 24 hours"
            else:
                limit = f"The limit of a day is {self.per_day}"
            return f"{limit} (--max-calls-per-day). Go on after {again}."
        return f"The limit of a start is {self.max_calls} (--max-calls). Go on at any time."

    def _explain(self, record: RunRecord) -> None:
        self.say("The campaign is not finished. The next start goes on with it.")
        if self.calls.refused:
            self.say(f"\nNo request is left. {self._limit()}")
            return
        provider, now = self.engine.router.global_provider, self.now()
        answer = next((s.detail for s in record.steps.values() if s.detail), "")
        if record.status_reason == "quota exhausted":
            again = free_again(self.allowance, now, record.resume_after)
            self.say(f"\nQUOTA USED UP at {provider}. Go on after {when(again)}. {answer}")
        else:
            again = now + timedelta(seconds=record.resume_after or 3600)
            self.say(f"\n{provider} asks to wait. Go on after {when(again)}. {answer}")


def not_available(record: RunRecord) -> list[str]:
    """The steps that failed because the provider was unavailable or did not answer in time."""
    return [name for name, step in record.steps.items() if step.error_type in NOT_AVAILABLE]


def expected_calls(series: Series, definition: WorkflowDefinition, case: LabCase) -> int:
    """The median so far for this brief, or an estimate from the simulated campaign."""
    known = [
        c.requests
        for c in series.campaigns
        if c.brief == case.id and c.in_one_go and c.result.completed
    ]
    if known:
        return ceil(median(known))
    return ceil(run_case(simulated_engine(), definition, case).llm_calls * REPAIRS)


def most_calls(series: Series, definition: WorkflowDefinition, case: LabCase) -> int:
    """What must be left for a campaign to begin: the most that one of the series has taken.

    Before the first one it is the estimate. With the median, the expensive campaigns would
    meet the limit of a start, and the report leaves the costs of those out.
    """
    known = [c.requests for c in series.campaigns if c.in_one_go and c.result.completed]
    return max(known) if known else expected_calls(series, definition, case)


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #
def write_report(folder: Path, now: datetime) -> str:
    text = report([read(path) for path in sorted(folder.glob("*.json"))], now)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(text, encoding="utf-8")
    return text


@contextmanager
def alone(folder: Path, live: bool) -> Iterator[None]:
    """One start at a time works in a folder: two would overwrite the state of each other.

    The lock ends with its process, so a start that crashed blocks nothing.
    """
    lock = RunLocks(folder).acquire("start") if live else None  # a dry run writes nothing
    if live and lock is None:
        raise SystemExit(
            f"Another start is working in {folder}. Wait until it has ended, or give this one "
            "a folder of its own with --folder."
        )
    try:
        yield
    finally:
        if lock is not None:
            lock.release()


def positive(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number from 1")
    return int(text)


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Write the same campaigns several times.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Only say what it would do (default)")
    mode.add_argument("--live", action="store_true", help="Send the requests")
    mode.add_argument("--report", action="store_true", help="Write the report again, no request")
    parser.add_argument("--provider", choices=sorted(ALLOWANCES), default="gemini")
    parser.add_argument("--model", help="One model for every step, not the defaults of the app")
    parser.add_argument("--workflow", default=WORKFLOW)
    parser.add_argument("--only", nargs="+", metavar="BRIEF", help="Ids of briefs of the corpus")
    parser.add_argument("--repetitions", type=positive, help=f"Of every brief ({REPETITIONS})")
    parser.add_argument(
        "--max-calls", type=positive, default=MAX_REQUESTS, help="Requests of this start"
    )
    parser.add_argument("--max-calls-per-day", type=positive, help="Of all starts of a day")
    parser.add_argument("--folder", type=Path, default=FOLDER)
    args = parser.parse_args(argv)
    default = args.model or get_profile(args.provider).default_model
    if not args.report and not default:
        parser.error(f"{args.provider} has no default model: name one with --model")
    return args


def main(argv: list[str] | None = None, *, now: Callable[[], datetime] | None = None) -> int:
    args = arguments(argv)
    clock = now or (lambda: datetime.now(timezone.utc))
    if isinstance(sys.stdout, io.TextIOWrapper):  # an answer may have what the console cannot show
        sys.stdout.reconfigure(encoding="utf-8")
    if args.report:
        print(write_report(args.folder, clock()))
        return 0
    try:
        with alone(args.folder, args.live):
            return _start(args, clock)
    except CampaignForgeError as exc:
        raise SystemExit(str(exc)) from exc
    except KeyboardInterrupt:
        print("\nInterrupted. The next start goes on from here.")
        return 130


def _start(args: argparse.Namespace, now: Callable[[], datetime]) -> int:
    cases = {case.id: case for case in load_dataset("corpus")[1]}
    if unknown := [brief for brief in args.only or () if brief not in cases]:
        raise SystemExit(f"No such brief: {', '.join(unknown)}. There are {', '.join(cases)}.")
    definition = get_template(args.workflow)
    allowance = ALLOWANCES[args.provider]
    per_day = args.max_calls_per_day or allowance.per_day
    ledger = Ledger(args.folder / f"{args.provider}.json")
    used = used_of(allowance, ledger.state.calls, now())
    budget = max(0, min(args.max_calls, per_day - used))
    calls = Calls(budget, allowance, ledger, now)
    engine, tools = engine_for(args.provider, args.model, calls, args.folder)
    setup = setup_of(engine, definition)
    series, news = _series(ledger.state, setup, args, now(), engine.router.simulated)

    missing = series.missing()
    needed = sum(expected_calls(series, definition, cases[brief]) for brief, _ in missing)
    print(
        f"{setup['workflow']} at {args.provider}: {len(series.briefs)} briefs x "
        f"{series.repetitions} repetitions. {len(series.campaigns)} campaigns are there, "
        f"{len(missing)} are missing, which takes about {needed} requests."
    )
    print("; ".join(f"{name}: {value}" for name, value in setup.items() if "model" in name))
    if news:
        print(news)
    span = "today" if allowance.reset is not None else "in the last 24 hours"
    print(
        f"This start may send {budget} requests: --max-calls is {args.max_calls}, and {span} "
        f"{used} of {per_day} are used. State: {ledger.path}"
    )
    if asked := [spec.name for spec in tools.specs() if spec.network]:
        print(
            f"The research steps also ask {' and '.join(asked)}. --max-calls does not count "
            "these requests."
        )
    if not args.live:
        print("Nothing was sent. Add --live to run it.")
        return 0
    engine.router.provider(args.provider)  # a missing key is an error now, not a failed campaign
    with ledger.change() as state:
        if series not in state.series:
            state.series.append(series)
    job = Job(
        engine=engine,
        definition=definition,
        cases=cases,
        series=series,
        ledger=ledger,
        calls=calls,
        allowance=allowance,
        max_calls=args.max_calls,
        per_day=per_day,
        by_day=per_day - used <= args.max_calls,
        now=now,
    )
    try:
        done = job.run()
    except KeyboardInterrupt:
        calls.stop()
        raise
    finally:
        write_report(args.folder, now())
    print(f"Report: {args.folder / 'report.md'}")
    return 0 if done else 1


def _series(
    state: State, setup: dict[str, str], args: argparse.Namespace, now: datetime, simulated: bool
) -> tuple[Series, str]:
    """The series that this start goes on with, and what is to be said about it."""
    series = next((one for one in reversed(state.series) if one.setup == setup), None)
    briefs = list(dict.fromkeys(args.only or ()))
    if series is not None:
        series.briefs = briefs or series.briefs
        series.repetitions = args.repetitions or series.repetitions
        return series, ""
    fresh = Series(
        started=now,
        setup=setup,
        simulated=simulated,
        briefs=briefs or list(BRIEFS),
        repetitions=args.repetitions or REPETITIONS,
    )
    if not state.series:
        return fresh, ""
    changed = differences(state.series[-1].setup, setup)
    return fresh, f"NEW SERIES, the old results stay apart. The setup has changed: {changed}."


if __name__ == "__main__":
    sys.exit(main())
