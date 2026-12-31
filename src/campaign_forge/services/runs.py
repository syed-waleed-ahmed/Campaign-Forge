"""Starting, tracking and controlling runs: the one place background execution lives.

Both the web app (local mode) and the API run workflows in background threads
inside one process (ADR-009: threads, not asyncio). :class:`RunService` owns
those threads, records errors that happen outside the engine's own record,
caps how many runs execute at once, and adds completed runs to campaign
history. Every call takes the caller's scope, so one tenant can never start,
read or control another tenant's run.

:class:`RunSlots` caps runs across several services: the public demo gives each
browser session its own service, and one shared pool of slots (ADR-037).
"""

from __future__ import annotations

import contextlib
import contextvars
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

from pydantic import BaseModel

from ..core.budget import BudgetLimits
from ..core.context import CancellationToken
from ..domain.artifacts import Artifact
from ..domain.scope import Scope
from ..exceptions import (
    CampaignForgeError,
    CapacityError,
    MemoryStoreError,
    RunNotFoundError,
    RunStateError,
)
from ..logging_config import get_logger
from ..memory.base import MemoryStore
from ..orchestration.definition import WorkflowDefinition
from ..orchestration.engine import RunResult, WorkflowEngine, new_run_id
from ..orchestration.history import HISTORY_KIND, remember_run
from ..orchestration.reuse import Reuse
from ..orchestration.state import RunRecord
from ..orchestration.store import RunPage
from ..security.redaction import redact
from .locks import RunLock, RunLocks

#: A run shows its final status a moment before its thread ends (it is still being added
#: to the history), so resuming or approving it waits this long for the thread.
_HANDOVER_SECONDS = 1.0
#: How often a cancel looks for the first checkpoint of a run that was just accepted.
_POLL_SECONDS = 0.01
_ELSEWHERE = "Run {} is executing in another process on the same data. Wait, or cancel it there."
#: Returns the budget for the next execution of a run (``None``: the run's own limits).
LimitsSource = Callable[[], BudgetLimits | None]

_log = get_logger("runs")


class RunSlots:
    """A cap on runs executing at once, shared by several :class:`RunService` objects."""

    def __init__(self, limit: int) -> None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        self.limit = limit
        self._active = 0
        self._lock = threading.Lock()

    @property
    def active(self) -> int:
        with self._lock:
            return self._active

    def acquire(self) -> None:
        """Take a slot.

        Raises:
            CapacityError: if every slot is taken.
        """
        with self._lock:
            if self._active >= self.limit:
                raise CapacityError(
                    f"{self._active} live runs are already executing (the limit is "
                    f"{self.limit}). Retry when one finishes."
                )
            self._active += 1

    def release(self) -> None:
        with self._lock:
            self._active = max(self._active - 1, 0)


class RunService:
    """Runs workflows synchronously or in background threads.

    Args:
        background: run in a thread and return at once (the API, the app's local
            mode), or finish before returning (the app's demo mode, which is instant).
        history: remember completed runs as campaign documents in ``memory``.
        max_active: the most background runs executing at once (``None``: no cap).
        slots: a pool shared with other services; every execution holds one slot.
        secrets: values to redact from recorded errors (key-shaped strings always are).
        locks: tell other processes on the same data which runs this one is executing.
    """

    def __init__(
        self,
        engine: WorkflowEngine,
        memory: MemoryStore,
        *,
        background: bool,
        history: bool = True,
        max_active: int | None = None,
        slots: RunSlots | None = None,
        secrets: Iterable[str] = (),
        locks: RunLocks | None = None,
    ) -> None:
        self.engine = engine
        self.memory = memory
        self.background = background
        self.history = history
        self.max_active = max_active
        self.slots = slots
        self._secrets = tuple(secrets)
        self._locks = locks
        self._threads: dict[str, threading.Thread] = {}
        self._errors: dict[str, str] = {}
        self._owners: dict[str, Scope] = {}
        self._claims: set[str] = set()
        #: Cancels a run from the moment it is accepted, before the engine knows it.
        self._start_tokens: dict[str, CancellationToken] = {}
        self._lock = threading.Lock()
        self._released = threading.Condition(self._lock)
        self._listeners: list[Callable[[RunRecord], None]] = []

    def when_executed(self, listener: Callable[[RunRecord], None]) -> None:
        """Call ``listener`` with the record each time a run stops: over, paused or waiting.

        A crash can prevent the call, so what it does must also be possible later.
        """
        self._listeners.append(listener)

    # ------------------------------------------------------------------ #
    # Commands
    # ------------------------------------------------------------------ #
    def start(
        self,
        definition: WorkflowDefinition,
        inputs: Mapping[str, BaseModel | Artifact],
        *,
        scope: Scope,
        run_id: str | None = None,
        reuse: Reuse | None = None,
        note: Callable[[], object] | None = None,
    ) -> str:
        """Validate, then start a run. Returns its id (a background run may still execute).

        ``run_id`` (from ``new_run_id()``) lets the caller note the run before it starts, in
        ``note``. Whoever finds the run by that note finds it executing: :meth:`is_still` says
        no, and :meth:`delete` refuses. If ``note`` raises, the run does not start. If there is
        no room for the run, the note is there already, and the caller takes it back.
        ``reuse``: what it may take over from earlier runs.

        Raises:
            WorkflowValidationError: if the definition is invalid; no run is created.
            CapacityError: if ``max_active`` background runs are already executing,
                or every shared slot is taken.
        """
        self.engine.validate(definition)
        run_id = run_id or new_run_id()
        token = CancellationToken()

        def work(_: BudgetLimits | None) -> RunResult:
            try:
                return self.engine.start(
                    definition,
                    inputs,
                    scope=scope,
                    run_id=run_id,
                    cancel_token=token,
                    reuse=reuse,
                )
            finally:
                self._forget_start(run_id)

        with self._lock:
            self._start_tokens[run_id] = token
        try:
            if note is not None and not self.background:
                note()
            self._dispatch(run_id, scope, work, check=note)
        except Exception:  # no room, or no thread: ``work`` never ran
            self._forget_start(run_id)
            raise
        return run_id

    def _forget_start(self, run_id: str) -> None:
        with self._lock:
            self._start_tokens.pop(run_id, None)

    def resume(self, run_id: str, *, scope: Scope, limits: LimitsSource | None = None) -> None:
        """Continue a paused or failed run, within the budget that ``limits`` returns.

        Raises:
            RunStateError: if the run is executing already, or its state forbids it. The
                run stays as it is.
            WorkflowValidationError: if the run's workflow is no longer valid. The run stays
                as it is.
        """
        self.engine.get(run_id, scope=scope)  # 404 before any thread starts
        self._dispatch(
            run_id,
            scope,
            lambda budget: self.engine.resume(run_id, scope=scope, limits=budget),
            limits,
            check=lambda: self.engine.check_resume(run_id, scope=scope),
        )

    def approve(
        self,
        run_id: str,
        step_id: str,
        *,
        scope: Scope,
        approved: bool,
        comment: str = "",
        edited_data: Mapping[str, Any] | None = None,
        limits: LimitsSource | None = None,
    ) -> None:
        """Approve a step that waits for a human, or reject it, which cancels the run.

        ``edited_data`` replaces the step's deliverable: all of its fields, as changed by
        the person who approves it.

        Raises:
            RunStateError: if the run is executing already, or the step does not wait for
                an approval. The run stays as it is.
            WorkflowValidationError: if an approved run's workflow is no longer valid. The
                run stays as it is, and the step can still be rejected.
            InvalidEditError: if the edit breaks the deliverable's contract. The run keeps
                waiting.
        """
        self.engine.get(run_id, scope=scope)
        self._dispatch(
            run_id,
            scope,
            lambda budget: self.engine.approve(
                run_id,
                step_id,
                scope=scope,
                approved=approved,
                comment=_decision(scope, comment, approved=approved),
                edited_data=edited_data,
                limits=budget,
            ),
            limits,
            check=lambda: self.engine.check_approval(
                run_id, step_id, scope=scope, approved=approved, edited_data=edited_data
            ),
        )

    def pause(self, run_id: str, *, scope: Scope) -> None:
        """Let a run stop after its current steps. It can be resumed.

        Raises:
            RunNotFoundError: if the run is unknown in this scope.
            RunStateError: if the run is not executing in this process.
        """
        self.engine.pause(run_id, scope=scope)

    def cancel(self, run_id: str, *, scope: Scope) -> RunRecord:
        """Cancel a run. One that is executing stops at its next safe point.

        Raises:
            RunNotFoundError: if the run is unknown in this scope.
            RunStateError: if the run is over, or another process is executing it.
        """
        record = self.record(run_id, scope=scope)
        # A lock has no scope: whose run it is has to be known before.
        if record is not None and self.runs_elsewhere(run_id):
            raise RunStateError(_ELSEWHERE.format(run_id))
        if self.is_running(run_id, scope=scope) and record is None:
            record = self._cancel_start(run_id, scope)
            if record is not None:
                return record
        return self.engine.cancel(run_id, scope=scope)

    def _cancel_start(self, run_id: str, scope: Scope) -> RunRecord | None:
        """Cancel a run that has no checkpoint yet, and return its first one.

        The token comes first: a short run could be over before a cancel that waits for
        the checkpoint. ``None`` if the run could not start.
        """
        with self._lock:
            token = self._start_tokens.get(run_id)
        if token is None:
            return None
        token.cancel()
        running = True
        record = None
        while record is None and running:
            time.sleep(_POLL_SECONDS)
            # In this order: a run that has ended made its last checkpoint before.
            running = self.is_running(run_id, scope=scope)
            record = self.record(run_id, scope=scope)
        return record

    def delete(self, run_id: str, *, scope: Scope) -> None:
        """Delete the record of a run and its entry in the history, if they are there.

        Raises:
            RunStateError: if the run is executing, here or in another process.
        """
        with self._claim(run_id):  # so it cannot be resumed meanwhile
            if self.is_running(run_id, scope=scope):
                raise RunStateError(f"Run {run_id} is executing; wait or cancel it.")
            with self._locked(run_id):  # nor by another process
                with contextlib.suppress(RunNotFoundError):
                    self.engine.store.delete(run_id, scope)
                self.memory.delete_reference(scope, HISTORY_KIND, run_id)

    # ------------------------------------------------------------------ #
    # Queries
    # ------------------------------------------------------------------ #
    def record(self, run_id: str, *, scope: Scope) -> RunRecord | None:
        """The run's latest checkpoint, or ``None`` before its first save (or if unknown)."""
        try:
            return self.engine.get(run_id, scope=scope)
        except RunNotFoundError:
            return None

    def runs(self, *, scope: Scope, limit: int | None = None, offset: int = 0) -> RunPage:
        """An overview of the runs, newest first."""
        return self.engine.list_summaries(scope=scope, limit=limit, offset=offset)

    def is_running(self, run_id: str, *, scope: Scope | None = None) -> bool:
        """Whether a background run executes now (only for its own scope, when given)."""
        with self._lock:
            thread = self._threads.get(run_id)
            owner = self._owners.get(run_id)
        if scope is not None and owner != scope:
            return False
        return thread is not None and thread.is_alive()

    def is_still(self, run_id: str, *, scope: Scope) -> bool:
        """Whether nothing works on the run. One that is just ending gets a moment for it."""
        with self._lock:
            thread = self._threads.get(run_id) if self._owners.get(run_id) == scope else None
        if thread is not None:
            thread.join(_HANDOVER_SECONDS)
        return not self.is_running(run_id, scope=scope) and not self.runs_elsewhere(run_id)

    def runs_elsewhere(self, run_id: str) -> bool:
        """Whether another process on the same data is executing the run now."""
        return self._locks is not None and not self.is_running(run_id) and self._locks.held(run_id)

    def error(self, run_id: str, *, scope: Scope | None = None) -> str | None:
        """An error that stopped a background run outside the engine's own record."""
        with self._lock:
            if scope is not None and self._owners.get(run_id) != scope:
                return None
            return self._errors.get(run_id)

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for t in self._threads.values() if t.is_alive())

    def wait(self, timeout: float = 30.0) -> bool:
        """Wait for every background run to finish (tests and shutdown). ``True`` if all did."""
        with self._lock:
            threads = list(self._threads.values())
        for thread in threads:
            thread.join(timeout)
        return not any(t.is_alive() for t in threads)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    @contextlib.contextmanager
    def _claim(self, run_id: str) -> Iterator[None]:
        """One request at a time for a run, while requests for other runs go on."""
        with self._released:
            self._released.wait_for(lambda: run_id not in self._claims)
            self._claims.add(run_id)
        try:
            yield
        finally:
            with self._released:
                self._claims.remove(run_id)
                self._released.notify_all()

    @contextlib.contextmanager
    def _locked(self, run_id: str) -> Iterator[None]:
        """Keep other processes from executing the run. The file of a dead one goes too."""
        lock = self._locks.acquire(run_id) if self._locks is not None else None
        if self._locks is not None and lock is None:
            raise RunStateError(_ELSEWHERE.format(run_id))
        try:
            yield
        finally:
            if lock is not None:
                lock.release()

    def _dispatch(
        self,
        run_id: str,
        scope: Scope,
        work: Callable[[BudgetLimits | None], RunResult],
        limits: LimitsSource | None = None,
        check: Callable[[], object] | None = None,
    ) -> None:
        """Do ``work`` for a run, with the budget ``limits`` returns once the run is still.

        A run that has just stopped for an approval may be finishing other steps. What
        is left of its budget is known only after that, so it is read here.

        ``work`` in a thread can refuse the run only after the caller has its answer, so
        ``check`` raises first if the run's state does not allow it.
        """
        budget: BudgetLimits | None = None
        lock: RunLock | None = None
        if not self.background:
            budget = limits() if limits is not None else None
            if self.slots is not None:
                self.slots.acquire()
            try:
                self._executed(work(budget).record)
            finally:
                if self.slots is not None:
                    self.slots.release()
            return

        def target() -> None:
            try:
                self._executed(work(budget).record)
            except CampaignForgeError as exc:
                if check is not None and isinstance(exc, RunStateError):
                    # The run changed after the check (a cancel came first). Its status
                    # says so; nothing went wrong with it.
                    _log.info("%s", exc)
                    return
                message = redact(str(exc), self._secrets)
                with self._lock:
                    self._errors[run_id] = message
                _log.warning("run %s stopped: %s", run_id, message)
            except Exception as exc:  # a worker thread must report, not die silently
                kind = f"Unexpected {type(exc).__name__}"
                message = redact(f"{kind}: {exc}", self._secrets)
                _log.error("run %s stopped: %s", run_id, message, exc_info=True)
                # The text of a system error has the path of a file on the server.
                reason = exc.strerror if isinstance(exc, OSError) else exc
                with self._lock:
                    self._errors[run_id] = redact(f"{kind}: {reason}", self._secrets)
            finally:
                if self.slots is not None:
                    self.slots.release()
                if lock is not None:
                    lock.release()

        with self._lock:
            previous = self._threads.get(run_id)
        if previous is not None:
            previous.join(_HANDOVER_SECONDS)
        # In a copy of the context, so the log of the run names the request that started it.
        thread = threading.Thread(
            target=contextvars.copy_context().run,
            args=(target,),
            name=f"campaign-forge-{run_id}",
            daemon=True,
        )
        with self._claim(run_id):  # of two requests at once, the second sees the first
            if self.is_running(run_id):
                raise RunStateError(f"Run {run_id} is executing; wait or cancel it.")
            if self._locks is not None:
                lock = self._locks.acquire(run_id)
                if lock is None:
                    raise RunStateError(_ELSEWHERE.format(run_id))
            try:
                # Both load the run, so not under the lock that every run shares.
                if check is not None:
                    check()
                budget = limits() if limits is not None else None
                with self._lock:
                    self._launch(run_id, scope, thread)
            except BaseException:  # the thread was never started
                if lock is not None:
                    lock.release()
                raise

    def _launch(self, run_id: str, scope: Scope, thread: threading.Thread) -> None:
        """Start and register the thread of a run, if there is room. Needs the lock.

        Raises:
            CapacityError: if there is no room; nothing is registered then.
        """
        active = sum(1 for t in self._threads.values() if t.is_alive())
        if self.max_active is not None and active >= self.max_active:
            raise CapacityError(
                f"{active} runs are already executing (the limit is {self.max_active}). "
                "Retry when one finishes."
            )
        if self.slots is not None:
            self.slots.acquire()
        try:
            # Under the lock: a second request must never see a thread that is not started.
            thread.start()
        except RuntimeError:  # the system gives no more threads
            if self.slots is not None:
                self.slots.release()
            raise
        self._errors.pop(run_id, None)
        self._threads[run_id] = thread
        self._owners[run_id] = scope
        # Forget finished threads so the registry stays bounded.
        for done in [k for k, t in self._threads.items() if not t.is_alive() and k != run_id]:
            del self._threads[done]

    def _executed(self, record: RunRecord) -> None:
        self._remember(record)
        for listener in self._listeners:
            try:
                listener(record)
            except Exception as exc:  # the run itself is fine, and it is saved
                _log.warning(
                    "run %s was not taken over: %s",
                    record.run_id,
                    redact(str(exc), self._secrets),
                )

    def _remember(self, record: RunRecord) -> None:
        if not self.history:
            return
        try:
            remember_run(self.memory, record)
        except MemoryStoreError as exc:  # history is a convenience: it never fails a run
            _log.warning("run %s is not in the campaign history: %s", record.run_id, exc)


def _decision(scope: Scope, comment: str, *, approved: bool) -> str | None:
    """What the run keeps of a decision: the comment and, in a team, the name of who made it."""
    if scope.person is None:
        return comment or None
    by = f"{'approved' if approved else 'rejected'} by {scope.person}"
    return f"{by}: {comment}" if comment else by
