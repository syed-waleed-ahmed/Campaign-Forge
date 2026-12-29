"""The workflow engine: deterministic, bounded, resumable multi-agent execution.

Rules (docs/ARCHITECTURE.md, "Orchestration engine"):

* **Ready-set scheduling.** A step runs when every step it depends on has
  finished. Independent ready steps run in parallel, up to ``max_parallel``.
* **Failure isolation.** A failed step skips only the steps that need its output.
  Independent branches continue, and completed artifacts are kept as partial
  results.
* **Bounded loops.** Retries (``retries``), critic revisions (``max_revisions``),
  the run :class:`~campaign_forge.core.budget.Budget`, each agent's
  ``max_calls``, and a per-step timeout all have hard limits.
* **Pause, don't lose.**
  - A quota or rate-limit error that was not retried pauses the run, with a
    ``resume_after`` hint.
  - Exhausting the budget also pauses it, and so does a person who asks for it: the
    steps that are running finish first.
  - The affected step goes back to pending, and every finished step stays done.
* **Approval gates.** A step marked ``approval`` waits for a human. Its
  dependants are blocked, while other branches carry on.
* **Idempotent resume.** Each step's result is keyed by a fingerprint of the agent,
  its critic and what its inputs say. Resuming reuses matching results and re-runs
  only what changed, failed or was never run.
* **Reuse.** A new run can take over finished steps of earlier runs (``reuse``). What
  it takes over is decided before its first step, by :meth:`WorkflowEngine.prepare`.

The main loop is the only code that mutates the run record. Worker threads run
agents and return results. A step that exceeds its timeout is abandoned: its
cancel token is set, and its thread ends at its next model call.
"""

from __future__ import annotations

import contextvars
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar

from pydantic import BaseModel

from ..config import AgentRoute
from ..core.agent import Agent, AgentOutput, AgentSpec, visible
from ..core.budget import Budget, BudgetLimits
from ..core.context import CancellationToken, RunContext
from ..core.events import Event, EventBus, EventType
from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact, ProducedBy
from ..domain.review import (
    PREVIOUS_DRAFT_INPUT,
    REVIEW_FEEDBACK_INPUT,
    REVIEW_SUBJECT_INPUT,
    ReviewResult,
)
from ..domain.scope import Scope
from ..exceptions import (
    AgentError,
    BudgetExceededError,
    InvalidEditError,
    LLMError,
    QuotaExhaustedError,
    RateLimitedError,
    RunCancelledError,
    RunStateError,
    StepTimeoutError,
    WorkflowValidationError,
)
from ..logging_config import get_logger
from ..providers.router import ProviderRouter
from ..security.redaction import redact
from ..tools.base import ToolBox
from .definition import StepDefinition, WorkflowDefinition, parse_ref, validate_definition
from .edits import edited_artifact
from .reuse import Reuse, fingerprint, fingerprint_by_id, reuse_key
from .state import RunRecord, RunStatus, SkipReason, StepState, StepStatus
from .store import InMemoryRunStore, RunPage, RunStore

ModelT = TypeVar("ModelT", bound=BaseModel)

_PAUSE_ERRORS = (QuotaExhaustedError, RateLimitedError, BudgetExceededError)
_POLL_SECONDS = 0.25
#: The reason of a run that :meth:`WorkflowEngine.pause` stopped, and no time to wait.
_USER_PAUSE: tuple[str, float | None] = ("paused by user", None)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_run_id() -> str:
    return f"run-{uuid.uuid4().hex[:12]}"


@dataclass
class RunResult:
    """The outcome of an engine call. ``errors`` holds the original exceptions (not persisted)."""

    record: RunRecord
    errors: dict[str, BaseException] = field(default_factory=dict)

    @property
    def status(self) -> RunStatus:
        return self.record.status

    @property
    def ok(self) -> bool:
        return self.record.status is RunStatus.COMPLETED

    def outputs(self) -> dict[str, Artifact]:
        return self.record.outputs()

    def output(self, name: str, model_cls: type[ModelT]) -> ModelT:
        """A declared output, validated into its typed model."""
        try:
            artifact = self.outputs()[name]
        except KeyError:
            raise KeyError(
                f"Output {name!r} is not available (run is {self.status.value})."
            ) from None
        return artifact.as_model(model_cls)

    def first_error(self) -> BaseException | None:
        """The first recorded failure, following the workflow's step order."""
        for step_id in self.record.definition.topological_order():
            if step_id in self.errors:
                return self.errors[step_id]
        return next(iter(self.errors.values()), None)


@dataclass(frozen=True)
class _StepOutcome:
    artifact: Artifact
    review: Artifact | None
    score: float | None
    revisions: int
    notes: tuple[str, ...]
    complete: bool


@dataclass(frozen=True)
class _Reviewed:
    """One version of a step's output with the critic's verdict on it."""

    output: AgentOutput
    verdict: AgentOutput
    score: float


@dataclass
class _Attempt:
    future: Future[_StepOutcome]
    token: CancellationToken
    deadline: float


class WorkflowEngine:
    """Runs, resumes, approves and cancels workflow runs."""

    def __init__(
        self,
        registry: AgentRegistry,
        router: ProviderRouter,
        *,
        store: RunStore | None = None,
        events: EventBus | None = None,
        clock: Callable[[], float] = time.monotonic,
        tools: ToolBox | None = None,
    ) -> None:
        self._registry = registry
        self._tools = tools
        self._router = router
        self._store: RunStore = store or InMemoryRunStore()
        self._events = events or EventBus()
        self._clock = clock
        self._active: dict[tuple[Scope, str], CancellationToken] = {}
        self._lock = threading.Lock()
        self._log = get_logger("engine")

    @property
    def registry(self) -> AgentRegistry:
        return self._registry

    @property
    def store(self) -> RunStore:
        return self._store

    @property
    def router(self) -> ProviderRouter:
        return self._router

    @property
    def events(self) -> EventBus:
        """Engine-wide event stream (every run publishes here)."""
        return self._events

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def validate(self, definition: WorkflowDefinition) -> None:
        validate_definition(definition, self._registry)

    def start(
        self,
        definition: WorkflowDefinition,
        inputs: Mapping[str, BaseModel | Artifact],
        *,
        scope: Scope | None = None,
        run_id: str | None = None,
        limits: BudgetLimits | None = None,
        overrides: Mapping[str, AgentRoute] | None = None,
        cancel_token: CancellationToken | None = None,
        reuse: Reuse | None = None,
    ) -> RunResult:
        """Validate and run a workflow to completion, a pause, or an approval gate.

        ``cancel_token`` lets the caller cancel the run before it has a checkpoint, which
        :meth:`cancel` needs. ``reuse`` is what the run may take over from earlier ones;
        without it every step runs.

        Raises:
            WorkflowValidationError: if the definition or inputs are invalid. No run
                is created in that case.
        """
        record = self.prepare(
            definition,
            inputs,
            scope=scope,
            run_id=run_id,
            limits=limits,
            overrides=overrides,
            reuse=reuse,
        )
        return self.execute(record, cancel_token)

    def prepare(
        self,
        definition: WorkflowDefinition,
        inputs: Mapping[str, BaseModel | Artifact],
        *,
        scope: Scope | None = None,
        run_id: str | None = None,
        limits: BudgetLimits | None = None,
        overrides: Mapping[str, AgentRoute] | None = None,
        reuse: Reuse | None = None,
    ) -> RunRecord:
        """The record of a new run before its first step, with what it takes over.

        Nothing runs and nothing is saved, so this also tells what a run would do.

        Raises:
            WorkflowValidationError: if the definition or inputs are invalid.
        """
        self.validate(definition)
        record = RunRecord.new(
            run_id=run_id or new_run_id(),
            scope=scope or Scope.local(),
            definition=definition,
            inputs=self._input_artifacts(definition, inputs),
            limits=limits or definition.limits,
            overrides=dict(overrides or {}),
        )
        if reuse is not None:
            self._take_over(record, reuse)
        return record

    def execute(
        self, record: RunRecord, cancel_token: CancellationToken | None = None
    ) -> RunResult:
        """Run a record from :meth:`prepare`."""
        with self._claim(record.run_id, record.scope, cancel_token) as cancel_token:
            record.set_status(RunStatus.PLANNING, "definition validated")
            record.set_status(RunStatus.RUNNING)
            self._store.save(record)
            return self._execute(record, cancel_token, started=True)

    def resume(
        self,
        run_id: str,
        *,
        scope: Scope | None = None,
        rerun: Iterable[str] = (),
        limits: BudgetLimits | None = None,
    ) -> RunResult:
        """Continue a paused, failed or interrupted run.

        Args:
            rerun: Step ids to run again even though they succeeded. Their
                dependants are re-run as well.
            limits: A new budget for this execution session.

        Raises:
            RunStateError: if the run is executing, is over, or waits for an approval, or
                a step in ``rerun`` is unknown.
            WorkflowValidationError: if its definition is no longer valid.
        """
        scope = scope or Scope.local()
        with self._claim(run_id, scope) as cancel_token:
            record = self._resumable(run_id, scope)
            forced = set(rerun)
            unknown = forced - set(record.steps)
            if unknown:
                raise RunStateError(f"Unknown step(s) to re-run: {', '.join(sorted(unknown))}.")
            if limits is not None:
                record.limits = limits
            self._prepare_resume(record, forced)
            record.set_status(RunStatus.RUNNING, "resumed")
            self._store.save(record)
            return self._execute(record, cancel_token)

    def check_resume(self, run_id: str, *, scope: Scope | None = None) -> RunRecord:
        """The run, if :meth:`resume` accepts it as it is now.

        For a caller that must answer before the run continues in another thread.

        Raises:
            RunStateError: if the run is executing, is over, or waits for an approval.
            WorkflowValidationError: if its definition is no longer valid.
        """
        scope = scope or Scope.local()
        self._ensure_idle(run_id, scope)
        return self._resumable(run_id, scope)

    def _resumable(self, run_id: str, scope: Scope) -> RunRecord:
        record = self._store.load(run_id, scope)
        if record.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
            raise RunStateError(f"Run {run_id} is {record.status.value}; start a new run instead.")
        if record.status is RunStatus.WAITING_FOR_APPROVAL:
            raise RunStateError(f"Run {run_id} is waiting for approval; approve or reject it.")
        self.validate(record.definition)
        return record

    def run_until_settled(
        self,
        result: RunResult,
        *,
        max_resumes: int,
        max_wait_s: float = 300.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> RunResult:
        """Resume a run paused by a rate limit, waiting out the provider's hint.

        For unattended use (CLI ``--auto-resume``, the eval harness). It stops after
        ``max_resumes``, on any other pause reason, or when the hint is longer than
        ``max_wait_s``. Budget pauses and exhausted quotas are never auto-resumed: a
        daily quota is a rolling window, so its short hint frees room for about one
        call, and resuming would only crawl (ADR-032).
        """
        for _ in range(max_resumes):
            record = result.record
            if record.status is not RunStatus.PAUSED or record.status_reason != "rate limited":
                break
            wait_s = record.resume_after if record.resume_after is not None else 60.0
            if wait_s > max_wait_s:
                break
            self._log.info(
                "Run %s paused (%s); resuming in %.0fs.",
                record.run_id,
                record.status_reason,
                wait_s,
            )
            sleep(wait_s)
            resumed = self.resume(record.run_id, scope=record.scope)
            result = RunResult(resumed.record, {**result.errors, **resumed.errors})
        return result

    def approve(
        self,
        run_id: str,
        step_id: str,
        *,
        scope: Scope | None = None,
        approved: bool = True,
        edited_data: Mapping[str, Any] | None = None,
        comment: str | None = None,
        limits: BudgetLimits | None = None,
    ) -> RunResult:
        """Approve (optionally with edits) or reject a step that waits for a human.

        Approval continues the run, within ``limits`` if given (a new budget for this
        execution session, as in :meth:`resume`). Rejection cancels it. ``edited_data`` is
        the whole deliverable as changed by a person; it must meet the agent's contract.

        Raises:
            RunStateError: if the run is executing, or the step does not wait for a human.
            InvalidEditError: if the edit breaks the contract. The run keeps waiting.
            WorkflowValidationError: if the step is approved, but the definition of the run
                is no longer valid.
        """
        scope = scope or Scope.local()
        with self._claim(run_id, scope) as cancel_token:
            record = self._awaiting_approval(run_id, step_id, scope, approved=approved)
            edited = self._edited(record, step_id, edited_data, approved=approved)
            if not approved:
                self._reject(record, step_id, comment or "Rejected by reviewer.")
                return RunResult(record)
            self._accept(record, step_id, edited, comment or "approved")
            if limits is not None:
                record.limits = limits
            if record.status is not RunStatus.WAITING_FOR_APPROVAL:
                self._store.save(record)
                return RunResult(record)
            record.set_status(RunStatus.RUNNING, f"step {step_id} approved")
            self._store.save(record)
            return self._execute(record, cancel_token)

    def _reject(self, record: RunRecord, step_id: str, reason: str) -> None:
        state = record.steps[step_id]
        state.status = StepStatus.FAILED
        state.error = reason
        state.error_type = "Rejected"
        state.finished_at = _now()
        self._cancel_record(record, f"step {step_id} rejected")

    @staticmethod
    def _edited(
        record: RunRecord, step_id: str, data: Mapping[str, Any] | None, *, approved: bool
    ) -> Artifact | None:
        """The checked edit of a waiting step, or ``None`` if its output stays as it is."""
        artifact_id = record.steps[step_id].artifact_id
        if data is None or artifact_id is None:
            return None
        if not approved:
            raise InvalidEditError(["a step cannot be edited and rejected at once"])
        original = record.artifacts[artifact_id]
        ref = record.definition.step(step_id).inputs.get("brand")
        brand = record.resolve(ref) if ref else None
        banned = brand.data.get("banned_terms", ()) if brand is not None else ()
        edited = edited_artifact(original, data, banned_terms=banned)
        return None if edited is original else edited

    def _accept(
        self, record: RunRecord, step_id: str, edited: Artifact | None, comment: str
    ) -> None:
        state = record.steps[step_id]
        if edited is not None:
            record.artifacts[edited.id] = edited
            state.artifact_id = edited.id
            state.incomplete = False
            state.notes = (*state.notes, "edited by reviewer")
        state.status = StepStatus.SUCCEEDED
        state.detail = comment
        self._publish_direct(record, EventType.STEP_FINISHED, f"{step_id} approved", step_id)

    def check_approval(
        self,
        run_id: str,
        step_id: str,
        *,
        scope: Scope | None = None,
        approved: bool = True,
        edited_data: Mapping[str, Any] | None = None,
    ) -> RunRecord:
        """The run, if :meth:`approve` accepts this answer for ``step_id`` as the run is now.

        Raises:
            RunStateError: if the run is executing, or the step does not wait for a human.
            WorkflowValidationError: if the step is approved, but the definition of the run
                is no longer valid. A rejection only cancels the run, so it is accepted.
            InvalidEditError: if ``edited_data`` breaks the contract of the deliverable.
        """
        scope = scope or Scope.local()
        self._ensure_idle(run_id, scope)
        record = self._awaiting_approval(run_id, step_id, scope, approved=approved)
        self._edited(record, step_id, edited_data, approved=approved)
        return record

    def _awaiting_approval(
        self, run_id: str, step_id: str, scope: Scope, *, approved: bool
    ) -> RunRecord:
        record = self._store.load(run_id, scope)
        state = record.steps.get(step_id)
        if state is None or state.status is not StepStatus.WAITING_FOR_APPROVAL:
            raise RunStateError(f"Step {step_id!r} of run {run_id} is not waiting for approval.")
        if approved:
            self.validate(record.definition)
        return record

    def cancel(self, run_id: str, *, scope: Scope | None = None) -> RunRecord:
        """Cancel a run. A run executing in this process stops at its next safe point.

        Raises:
            RunStateError: if the run is over.
        """
        scope = scope or Scope.local()
        own = CancellationToken()
        holder = self._hold(run_id, scope, own)
        if holder is not own:
            holder.cancel()
            return self._store.load(run_id, scope)
        try:
            record = self._store.load(run_id, scope)
            if record.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
                raise RunStateError(f"Run {run_id} is already {record.status.value}.")
            self._cancel_record(record, "cancelled by user")
            return record
        finally:
            self._release(run_id, scope)

    def pause(self, run_id: str, *, scope: Scope | None = None) -> None:
        """Let a run that is executing in this process stop after its current steps.

        A run without another step to start just ends. One that waits for an approval by
        then keeps waiting for it.

        Raises:
            RunStateError: if the run is not executing here.
        """
        scope = scope or Scope.local()
        self._store.load(run_id, scope)  # 404 for an unknown one
        with self._lock:
            token = self._active.get((scope, run_id))
        if token is None:
            raise RunStateError(f"Run {run_id} is not executing here, so it cannot be paused.")
        token.pause()

    def pausing(self, run_id: str, *, scope: Scope | None = None) -> bool:
        """Whether the run is executing here and will stop after its current steps."""
        with self._lock:
            token = self._active.get((scope or Scope.local(), run_id))
        return token is not None and token.pausing

    def get(self, run_id: str, *, scope: Scope | None = None) -> RunRecord:
        return self._store.load(run_id, scope or Scope.local())

    def list_summaries(
        self, *, scope: Scope | None = None, limit: int | None = None, offset: int = 0
    ) -> RunPage:
        """An overview of the runs, newest first. Records that cannot be read are named."""
        return self._store.list_summaries(scope or Scope.local(), limit=limit, offset=offset)

    def list_runs(self, *, scope: Scope | None = None) -> list[RunRecord]:
        """Every record that can be read, newest first. Slow: prefer the summaries."""
        return self._store.list_runs(scope or Scope.local())

    # ------------------------------------------------------------------ #
    # One holder per run
    # ------------------------------------------------------------------ #
    def _hold(self, run_id: str, scope: Scope, token: CancellationToken) -> CancellationToken:
        """Hold a run with ``token``. Returns the token that holds it, maybe an earlier one."""
        with self._lock:
            return self._active.setdefault((scope, run_id), token)

    def _release(self, run_id: str, scope: Scope) -> None:
        with self._lock:
            del self._active[(scope, run_id)]

    @contextmanager
    def _claim(
        self, run_id: str, scope: Scope, token: CancellationToken | None = None
    ) -> Iterator[CancellationToken]:
        """Hold a run from before its first save until after its last one.

        A cancel in between reaches the run through the token. Without the claim it would
        change the stored record, and the next save of the run would undo that.

        Raises:
            RunStateError: if the run is executing already.
        """
        token = token or CancellationToken()
        if self._hold(run_id, scope, token) is not token:
            raise self._executing(run_id)
        try:
            yield token
        finally:
            self._release(run_id, scope)

    def _ensure_idle(self, run_id: str, scope: Scope) -> None:
        with self._lock:
            if (scope, run_id) in self._active:
                raise self._executing(run_id)

    @staticmethod
    def _executing(run_id: str) -> RunStateError:
        return RunStateError(f"Run {run_id} is executing; wait or cancel it.")

    # ------------------------------------------------------------------ #
    # Execution
    # ------------------------------------------------------------------ #
    def _execute(
        self, record: RunRecord, cancel_token: CancellationToken, *, started: bool = False
    ) -> RunResult:
        definition = record.definition
        budget = Budget(record.limits, clock=self._clock)
        bus = EventBus()
        record_lock = threading.Lock()

        changes = 0

        def on_event(event: Event) -> None:
            nonlocal changes
            with record_lock:
                record.add_event(event)
                changes += 1
            self._events.publish(event)

        bus.subscribe(on_event)
        ctx = RunContext(
            run_id=record.run_id,
            router=self._router,
            scope=record.scope,
            budget=budget,
            events=bus,
            cancel_token=cancel_token,
            overrides=dict(record.overrides),
            tools=self._tools,
        )
        base_usage, base_calls = record.usage, record.llm_calls

        saved: object = None

        def save() -> None:
            """Checkpoint the run, unless nothing changed since the last checkpoint."""
            nonlocal saved
            snapshot = budget.snapshot()
            with record_lock:
                record.usage = base_usage + snapshot.usage
                record.llm_calls = base_calls + snapshot.llm_calls
                steps = tuple((s.status, s.attempts) for s in record.steps.values())
                state = (changes, record.status, record.usage, record.llm_calls, steps)
                if state == saved:
                    return
                record.touch()
                self._store.save(record)
                saved = state

        def emit(kind: EventType, message: str, step_id: str | None = None, **data: Any) -> None:
            bus.publish(
                Event(type=kind, run_id=record.run_id, step_id=step_id, message=message, data=data)
            )

        errors: dict[str, BaseException] = {}
        attempts: dict[str, _Attempt] = {}
        pause: tuple[str, float | None] | None = None
        executor = ThreadPoolExecutor(
            max_workers=definition.max_parallel, thread_name_prefix=f"cf-{record.run_id}"
        )
        emit(
            EventType.RUN_STARTED,
            f"{'Started' if started else 'Resumed'} {definition.id}@{definition.version}",
        )
        try:
            while True:
                if cancel_token.cancelled:
                    break
                if pause is None:
                    try:
                        budget.check_time()
                    except BudgetExceededError as exc:
                        errors.setdefault("__run__", exc)
                        pause = (f"budget exceeded: {exc.limit}", None)
                if pause is None and cancel_token.pausing and self._has(record, StepStatus.PENDING):
                    pause = _USER_PAUSE
                if pause is None:
                    for step_id in self._schedule(record, running=set(attempts)):
                        if len(attempts) >= definition.max_parallel:
                            break
                        attempts[step_id] = self._launch(executor, record, step_id, ctx, emit)
                    save()
                if not attempts:
                    break
                for step_id, timed_out in self._wait(attempts):
                    attempt = attempts.pop(step_id)
                    hint = self._apply(record, step_id, attempt, timed_out, errors, emit)
                    if hint is not None and pause is None:
                        pause = hint
                save()

            if cancel_token.cancelled:
                for attempt in attempts.values():
                    attempt.token.cancel()
                self._cancel_open_steps(record)
                record.set_status(RunStatus.CANCELLED, "cancelled by user")
            elif pause is not None and not (
                pause is _USER_PAUSE and self._has(record, StepStatus.WAITING_FOR_APPROVAL)
            ):
                record.set_status(RunStatus.PAUSED, pause[0])
                record.resume_after = pause[1]
            else:
                self._finish(record)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        emit(
            EventType.RUN_FINISHED,
            f"Run {record.status.value}"
            + (f": {record.status_reason}" if record.status_reason else ""),
            status=record.status.value,
        )
        save()
        return RunResult(record, errors)

    def _schedule(self, record: RunRecord, *, running: set[str]) -> list[str]:
        """Mark skippable steps and return the steps ready to launch, in order."""
        definition = record.definition
        ready: list[str] = []
        for step_id in definition.topological_order():
            state = record.steps[step_id]
            if state.status is not StepStatus.PENDING or step_id in running:
                continue
            step = definition.step(step_id)
            if not step.enabled:
                self._skip(state, SkipReason.DISABLED, "disabled by plan")
                continue
            if any(not record.steps[dep].terminal for dep in step.dependencies()):
                continue
            # Conditions first: a step whose condition is false (e.g. no brand was given)
            # is skipped for that reason, not reported as missing an input.
            if not all(c.evaluate(self._artifact(record, c.source)) for c in step.when):
                self._skip(state, SkipReason.CONDITION, "condition not met")
                continue
            spec = self._registry.spec(step.agent)
            required = {item.name for item in spec.required_inputs}
            missing = [
                f"{name} ({ref})"
                for name, ref in step.inputs.items()
                if name in required and not self._available(record, ref)
            ]
            if missing:
                self._skip(state, SkipReason.DEPENDENCY, "missing input: " + ", ".join(missing))
                continue
            ready.append(step_id)
        return ready

    def _launch(
        self,
        executor: ThreadPoolExecutor,
        record: RunRecord,
        step_id: str,
        ctx: RunContext,
        emit: Callable[..., None],
    ) -> _Attempt:
        step = record.definition.step(step_id)
        spec = self._registry.spec(step.agent)
        inputs = self._step_inputs(record, step)
        state = record.steps[step_id]
        state.status = StepStatus.RUNNING
        state.attempts += 1
        state.started_at = _now()
        state.finished_at = None
        state.input_fingerprint, state.reuse_key = self._keys(record, step, spec, inputs)
        step_ctx = ctx.for_step(step_id)
        timeout = step.timeout_s or spec.limits.timeout_s
        emit(EventType.STEP_STARTED, f"{step_id}: {spec.name}", step_id, attempt=state.attempts)
        # In a copy of the context, so the log lines of the step name the request too.
        context = contextvars.copy_context()
        future = executor.submit(context.run, self._run_step, step, inputs, step_ctx)
        return _Attempt(
            future=future, token=step_ctx.cancel_token, deadline=self._clock() + timeout
        )

    def _wait(self, attempts: Mapping[str, _Attempt]) -> list[tuple[str, bool]]:
        """Wait briefly for progress; return ``(step_id, timed_out)`` for finished steps."""
        now = self._clock()
        nearest = min(a.deadline for a in attempts.values())
        done, _ = wait(
            [a.future for a in attempts.values()],
            timeout=max(0.0, min(nearest - now, _POLL_SECONDS)),
            return_when=FIRST_COMPLETED,
        )
        finished = [(sid, False) for sid, a in attempts.items() if a.future in done]
        if finished:
            return finished
        now = self._clock()
        expired = [(sid, True) for sid, a in attempts.items() if now >= a.deadline]
        for step_id, _ in expired:
            attempts[step_id].token.cancel()
        return expired

    def _apply(
        self,
        record: RunRecord,
        step_id: str,
        attempt: _Attempt,
        timed_out: bool,
        errors: dict[str, BaseException],
        emit: Callable[..., None],
    ) -> tuple[str, float | None] | None:
        """Apply one finished attempt to the record. Returns a pause hint, if any."""
        step = record.definition.step(step_id)
        exc: BaseException | None
        if timed_out:
            exc = StepTimeoutError(step.agent, f"step {step_id!r} exceeded its time limit")
        else:
            exc = attempt.future.exception()
        record.steps[step_id].finished_at = _now()
        if exc is None:
            self._apply_outcome(record, step, attempt.future.result(), emit)
            return None
        errors[step_id] = exc
        return self._apply_error(record, step, exc, emit)

    @staticmethod
    def _apply_outcome(
        record: RunRecord, step: StepDefinition, outcome: _StepOutcome, emit: Callable[..., None]
    ) -> None:
        state = record.steps[step.id]
        record.artifacts[outcome.artifact.id] = outcome.artifact
        state.artifact_id = outcome.artifact.id
        if outcome.review is not None:
            record.artifacts[outcome.review.id] = outcome.review
            state.review_artifact_id = outcome.review.id
        state.review_score = outcome.score
        state.revisions = outcome.revisions
        state.notes = outcome.notes
        state.incomplete = not outcome.complete
        state.error = state.error_type = None
        if step.review is not None and outcome.review is None:
            state.detail = outcome.notes[-1]
            emit(EventType.WARNING, f"{step.id}: {state.detail}", step.id)
        if step.approval:
            state.status = StepStatus.WAITING_FOR_APPROVAL
            emit(EventType.APPROVAL_REQUESTED, f"{step.id} awaits approval", step.id)
        else:
            state.status = StepStatus.SUCCEEDED
            emit(EventType.STEP_FINISHED, f"{step.id} succeeded", step.id, status="succeeded")

    def _apply_error(
        self,
        record: RunRecord,
        step: StepDefinition,
        exc: BaseException,
        emit: Callable[..., None],
    ) -> tuple[str, float | None] | None:
        """Pause, retry or fail a step. Returns the pause hint when the run must pause."""
        state = record.steps[step.id]
        if isinstance(exc, RunCancelledError):
            state.status = StepStatus.CANCELLED
            return None
        # Provider errors arrive redacted, but any other exception's text is recorded
        # here, shown in the app and saved in checkpoints: redact it first.
        message = redact(str(exc), self._router.secret_values)
        if isinstance(exc, _PAUSE_ERRORS):
            state.reset()
            state.detail = f"paused: {type(exc).__name__}: {message}"
            emit(EventType.WARNING, f"{step.id} paused: {message}", step.id)
            if isinstance(exc, QuotaExhaustedError):
                return ("quota exhausted", exc.resume_after)
            if isinstance(exc, RateLimitedError):
                return ("rate limited", exc.retry_after)
            return (f"budget exceeded: {exc.limit}", None)
        if state.attempts <= step.retries:
            state.status = StepStatus.PENDING
            state.detail = f"retrying after {type(exc).__name__}"
            emit(EventType.WARNING, f"{step.id} failed, retrying: {message}", step.id)
            return None
        state.status = StepStatus.FAILED
        state.error = message
        state.error_type = type(exc).__name__
        emit(EventType.STEP_FINISHED, f"{step.id} failed: {message}", step.id, status="failed")
        return None

    def _run_step(
        self, step: StepDefinition, inputs: Mapping[str, Artifact], ctx: RunContext
    ) -> _StepOutcome:
        """Run one step (agent plus optional bounded review). Executes in a worker thread."""
        agent = self._registry.create(step.agent)
        own_inputs = visible(agent.spec, inputs)
        output = self._invoke(agent, own_inputs, ctx)
        if step.review is None:
            return _StepOutcome(
                output.artifact, None, None, 0, tuple(output.notes), output.complete
            )

        critic = self._registry.create(step.review.critic)
        # The critic also receives any of the step's inputs it declares (e.g. the brief).
        critic_context = visible(critic.spec, inputs, within=agent.spec)

        def review(candidate: AgentOutput) -> _Reviewed:
            subject = {**critic_context, REVIEW_SUBJECT_INPUT: candidate.artifact}
            verdict = self._invoke(critic, subject, ctx)
            score = verdict.artifact.as_model(ReviewResult).score
            return _Reviewed(candidate, verdict, score)

        takes_draft = any(item.name == PREVIOUS_DRAFT_INPUT for item in agent.spec.inputs)
        best: _Reviewed | None = None
        revisions = 0
        notes: list[str] = []
        try:
            best = review(output)
            while best.score < step.review.threshold and revisions < step.review.max_revisions:
                ctx.budget.charge_revision()
                revisions += 1
                revision = {**own_inputs, REVIEW_FEEDBACK_INPUT: best.verdict.artifact}
                if takes_draft:
                    revision[PREVIOUS_DRAFT_INPUT] = best.output.artifact
                candidate = review(self._invoke(agent, revision, ctx))
                if candidate.score >= best.score:
                    best = candidate
                else:
                    notes.append(
                        f"kept the version that scored {best.score:.2f}: "
                        f"revision {revisions} scored {candidate.score:.2f}"
                    )
        except _PAUSE_ERRORS:
            raise
        except (LLMError, AgentError) as exc:
            # A finished text is not lost because the critic, or the writer of a better
            # version, gave no answer. The step says what is missing.
            reason = " ".join(redact(str(exc), self._router.secret_values).split())[:300]
            if best is None:
                note = f"not reviewed, the critic gave no usable answer: {reason}"
                return _StepOutcome(
                    output.artifact, None, None, 0, (*output.notes, note), output.complete
                )
            notes.append(
                f"kept the version that scored {best.score:.2f}: "
                f"revision {revisions} was not written or not reviewed: {reason}"
            )
        if best.score < step.review.threshold:
            notes.append(
                f"review score {best.score:.2f} is below {step.review.threshold:.2f} "
                f"after {revisions} revision(s)"
            )
        return _StepOutcome(
            best.output.artifact,
            best.verdict.artifact,
            best.score,
            revisions,
            (*best.output.notes, *(f"review: {note}" for note in best.verdict.notes), *notes),
            best.output.complete,
        )

    @staticmethod
    def _invoke(agent: Agent, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        ctx.cancel_token.raise_if_cancelled()
        output = agent.run(inputs, ctx.for_invocation())
        expected = agent.spec.output_kind
        if output.artifact.kind != expected:
            raise AgentError(agent.spec.id, f"returned {output.artifact.kind}, expected {expected}")
        return output

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _input_artifacts(
        self, definition: WorkflowDefinition, inputs: Mapping[str, BaseModel | Artifact]
    ) -> dict[str, Artifact]:
        problems: list[str] = []
        missing = sorted(set(definition.inputs) - set(inputs))
        extra = sorted(set(inputs) - set(definition.inputs) - set(definition.optional_inputs))
        if missing:
            problems.append(f"missing workflow input(s): {', '.join(missing)}")
        if extra:
            problems.append(f"unknown workflow input(s): {', '.join(extra)}")
        artifacts: dict[str, Artifact] = {}
        declared = {**definition.optional_inputs, **definition.inputs}
        for name, kind in declared.items():
            value = inputs.get(name)
            if isinstance(value, Artifact):
                if value.kind != kind:
                    problems.append(f"input {name!r} must be {kind}, got {value.kind}")
                artifacts[name] = value
            elif isinstance(value, BaseModel):
                artifacts[name] = Artifact.from_model(
                    kind, value, produced_by=ProducedBy(agent_id="user")
                )
            elif value is not None:
                problems.append(f"input {name!r} must be a Pydantic model or an Artifact")
        if problems:
            raise WorkflowValidationError(problems)
        return artifacts

    @staticmethod
    def _available(record: RunRecord, ref: str) -> bool:
        kind, name = parse_ref(ref)
        if kind == "input":
            return name in record.inputs
        return record.steps[name].status is StepStatus.SUCCEEDED

    def _artifact(self, record: RunRecord, ref: str) -> Artifact | None:
        return record.resolve(ref) if self._available(record, ref) else None

    def _step_inputs(self, record: RunRecord, step: StepDefinition) -> dict[str, Artifact]:
        inputs: dict[str, Artifact] = {}
        for name, ref in step.inputs.items():
            artifact = self._artifact(record, ref)
            if artifact is not None:
                inputs[name] = artifact
        return inputs

    def _keys(
        self,
        record: RunRecord,
        step: StepDefinition,
        spec: AgentSpec,
        inputs: Mapping[str, Artifact],
    ) -> tuple[str, str | None]:
        """What a resume and what a later run compare a result of this step with."""
        critic = self._registry.spec(step.review.critic) if step.review is not None else None
        result = fingerprint(step, spec, inputs, critic)
        key = reuse_key(result, spec, critic, self._router, record.overrides, self._tools)
        if record.fingerprint_format == 1:
            result = fingerprint_by_id(step, spec, inputs)
        return result, key

    def _take_over(self, record: RunRecord, reuse: Reuse) -> None:
        """Finish the steps whose results still hold, and leave out what nobody asked for.

        The conditions of the workflow are decided as in a run. A step after one that runs
        is never taken over, so what this decides is what the run does, and can be counted.
        """
        definition = record.definition
        wanted = set(definition.step_ids())
        if reuse.only is not None:
            wanted = {reuse.only} | definition.ancestors({reuse.only})
        to_run: set[str] = set()
        while ready := self._schedule(record, running=to_run):
            for step_id in ready:
                step = definition.step(step_id)
                spec = self._registry.spec(step.agent)
                _, key = self._keys(record, step, spec, self._step_inputs(record, step))
                found = reuse.take_over(step_id, key)
                if found is None:
                    to_run.add(step_id)
                    continue
                state, artifacts = found
                if step.review is not None and state.review_artifact_id is None:
                    state.detail = f"{state.detail}, not reviewed"
                state.finished_at = _now()
                record.steps[step_id] = state
                record.artifacts.update({artifact.id: artifact for artifact in artifacts})
                # Not published: this may be a plan, and then there is no such run.
                record.add_event(
                    Event(
                        type=EventType.STEP_FINISHED,
                        run_id=record.run_id,
                        step_id=step_id,
                        message=f"{step_id} {state.detail}",
                        data={"status": "succeeded", "reused_from": state.reused_from},
                    )
                )
        for step_id in set(definition.step_ids()) - wanted:
            state = record.steps[step_id]
            if not state.terminal or state.skip_reason is SkipReason.DEPENDENCY:
                self._skip(state, SkipReason.NOT_REQUESTED, "not part of this run")

    @staticmethod
    def _skip(state: StepState, reason: SkipReason, detail: str) -> None:
        state.status = StepStatus.SKIPPED
        state.skip_reason = reason
        state.detail = detail
        state.finished_at = _now()

    @staticmethod
    def _has(record: RunRecord, status: StepStatus) -> bool:
        return any(state.status is status for state in record.steps.values())

    def _finish(self, record: RunRecord) -> None:
        waiting = [
            s.step_id for s in record.steps.values() if s.status is StepStatus.WAITING_FOR_APPROVAL
        ]
        if waiting:
            record.set_status(
                RunStatus.WAITING_FOR_APPROVAL, "awaiting approval: " + ", ".join(waiting)
            )
            return
        problems: list[str] = []
        for step in record.definition.steps:
            state = record.steps[step.id]
            if step.optional:
                continue
            if state.status is StepStatus.FAILED:
                problems.append(f"{step.id} failed")
            elif state.status is StepStatus.SKIPPED and state.skip_reason is SkipReason.DEPENDENCY:
                problems.append(f"{step.id} skipped ({state.detail})")
            elif not state.terminal:
                problems.append(f"{step.id} did not run")
        if problems:
            record.set_status(RunStatus.FAILED, "; ".join(problems))
        else:
            record.set_status(RunStatus.COMPLETED)

    @staticmethod
    def _cancel_open_steps(record: RunRecord) -> None:
        for state in record.steps.values():
            if not state.terminal:
                state.status = StepStatus.CANCELLED
                state.finished_at = _now()

    def _cancel_record(self, record: RunRecord, reason: str) -> None:
        self._cancel_open_steps(record)
        record.set_status(RunStatus.CANCELLED, reason)
        self._publish_direct(record, EventType.RUN_FINISHED, f"Run cancelled: {reason}")
        self._store.save(record)

    def _publish_direct(
        self, record: RunRecord, kind: EventType, message: str, step_id: str | None = None
    ) -> None:
        event = Event(type=kind, run_id=record.run_id, step_id=step_id, message=message)
        record.add_event(event)
        self._events.publish(event)

    def _prepare_resume(self, record: RunRecord, forced: set[str]) -> None:
        """Reset what must run again; keep every result whose fingerprint still matches."""
        definition = record.definition
        dirty = set(forced)
        for step_id in definition.topological_order():
            state = record.steps[step_id]
            if step_id in dirty:
                continue
            if state.status is StepStatus.SUCCEEDED:
                step = definition.step(step_id)
                spec = self._registry.spec(step.agent)
                current, _ = self._keys(record, step, spec, self._step_inputs(record, step))
                if current != state.input_fingerprint:
                    dirty.add(step_id)
            elif state.status is StepStatus.WAITING_FOR_APPROVAL:
                continue
            elif not (
                state.status is StepStatus.SKIPPED
                and state.skip_reason is not SkipReason.DEPENDENCY
            ):
                dirty.add(step_id)
        for step_id in dirty | definition.descendants(dirty):
            record.steps[step_id].reset()
