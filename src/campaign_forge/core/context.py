"""The run context: the single gateway through which agents reach a model.

Every LLM call of an engine run goes through :meth:`RunContext.complete`, which:

1. checks cancellation;
2. reserves the call against the run budget;
3. routes it to a provider, applying policy and any explicit fallback;
4. records the measured usage;
5. publishes events.

Agents therefore cannot bypass limits or make untracked calls.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from pydantic import BaseModel

from ..config import AgentRoute
from ..domain.provenance import Evidence
from ..domain.scope import Scope
from ..domain.usage import TokenUsage
from ..exceptions import (
    AgentError,
    InvalidJsonError,
    RunCancelledError,
    ToolError,
    TruncatedResponseError,
    UnusableResponseError,
)
from ..logging_config import get_logger, log_context
from ..providers.base import (
    ChatMessage,
    CompletionRequest,
    CompletionResponse,
    StructuredResult,
)
from ..providers.router import ProviderRouter
from ..providers.structured import run_structured
from ..security.redaction import redact
from ..tools.base import EvidenceStore, ToolBox
from .agent import AgentSpec
from .budget import Budget, BudgetLimits
from .events import Event, EventBus, EventType

ModelT = TypeVar("ModelT", bound=BaseModel)
_log = get_logger("context")


class CancellationToken:
    """Cooperative cancellation. A child token is cancelled when it or any parent is.

    The token of a run can also ask it to pause: the engine then starts no further step.
    """

    def __init__(self, parent: CancellationToken | None = None) -> None:
        self._event = threading.Event()
        self._pause = threading.Event()
        self._parent = parent

    def cancel(self) -> None:
        self._event.set()

    def pause(self) -> None:
        self._pause.set()

    @property
    def pausing(self) -> bool:
        return self._pause.is_set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set() or (self._parent is not None and self._parent.cancelled)

    def child(self) -> CancellationToken:
        """A token that can be cancelled on its own (e.g. a timed-out step) or with this one."""
        return CancellationToken(parent=self)

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise RunCancelledError("The run was cancelled.")


class CallCounter:
    """Counts model calls made by one agent invocation against its ``max_calls`` limit."""

    def __init__(self) -> None:
        self._calls = 0
        self._lock = threading.Lock()

    @property
    def calls(self) -> int:
        with self._lock:
            return self._calls

    def charge(self, spec: AgentSpec) -> None:
        with self._lock:
            if self._calls >= spec.limits.max_calls:
                raise AgentError(
                    spec.id,
                    f"exceeded its limit of {spec.limits.max_calls} model calls per invocation.",
                )
            self._calls += 1


def _second_try(request: CompletionRequest, max_tokens: int, problem: str) -> CompletionRequest:
    """The same request with half as much room again, and the wish for a shorter answer."""
    words = max(50, int(max_tokens * 0.55))
    note = (
        f"\n\nIMPORTANT: a previous answer to this request was {problem}. "
        f"Answer again completely, in at most {words} words, keeping any required format."
    )
    messages = list(request.messages)
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].role == "user":
            messages[index] = ChatMessage(role="user", content=messages[index].content + note)
            break
    return request.model_copy(update={"messages": tuple(messages), "extra_tokens": max_tokens // 2})


@dataclass
class RunContext:
    """Per-run services handed to every agent."""

    run_id: str
    router: ProviderRouter
    scope: Scope = field(default_factory=Scope.local)
    budget: Budget = field(default_factory=Budget)
    events: EventBus = field(default_factory=EventBus)
    cancel_token: CancellationToken = field(default_factory=CancellationToken)
    overrides: dict[str, AgentRoute] = field(default_factory=dict)
    step_id: str | None = None
    call_counter: CallCounter | None = None
    tools: ToolBox | None = None
    evidence: EvidenceStore = field(default_factory=EvidenceStore)

    def for_step(self, step_id: str) -> RunContext:
        """A view of this context for one step: same budget and events, own cancel token."""
        return replace(self, step_id=step_id, cancel_token=self.cancel_token.child())

    def for_invocation(self) -> RunContext:
        """A view that enforces the invoked agent's ``max_calls`` limit."""
        return replace(self, call_counter=CallCounter())

    @classmethod
    def create(
        cls,
        router: ProviderRouter,
        *,
        scope: Scope | None = None,
        limits: BudgetLimits | None = None,
        events: EventBus | None = None,
        run_id: str | None = None,
    ) -> RunContext:
        return cls(
            run_id=run_id or f"run-{uuid.uuid4().hex[:12]}",
            router=router,
            scope=scope or Scope.local(),
            budget=Budget(limits),
            events=events or EventBus(),
        )

    def complete(
        self,
        spec: AgentSpec,
        request: CompletionRequest,
        *,
        step_id: str | None = None,
        avoid_model: str | None = None,
    ) -> CompletionResponse:
        """Perform one budgeted, routed, observable LLM call on behalf of an agent.

        A judge names in ``avoid_model`` the model that wrote what it judges, so that
        another one answers if the provider has one (ADR-059).
        """
        step_id = step_id or self.step_id
        self.cancel_token.raise_if_cancelled()
        override = self.overrides.get(spec.id)
        # Precedence: request > run override > configured agent override > spec default.
        max_tokens = (
            request.max_tokens
            or self.router.configured_max_tokens(spec.id, override)
            or spec.limits.max_tokens
        )
        metadata = {**request.metadata, "agent": spec.id, "run_id": self.run_id}
        routed = request.model_copy(update={"max_tokens": max_tokens, "metadata": metadata})

        def reserve(prepared: CompletionRequest) -> None:
            if self.call_counter is not None:
                self.call_counter.charge(spec)
            self.budget.reserve_call(max_tokens + prepared.extra_tokens)

        def call(prepared: CompletionRequest) -> CompletionResponse:
            try:
                with log_context(run_id=self.run_id, step_id=step_id or ""):
                    return self.router.complete(
                        spec.id,
                        prepared,
                        model_class=spec.model_class,
                        provider_preference=spec.provider,
                        override=override,
                        avoid_model=avoid_model,
                    )
            except UnusableResponseError as exc:
                # The answer is lost, its tokens are not: they count for the budget too.
                self.budget.record_usage(exc.usage or TokenUsage.unreported())
                raise

        reserve(routed)
        try:
            response = call(routed)
        except (TruncatedResponseError, InvalidJsonError) as exc:
            # One bounded recovery: ask again for a shorter, complete answer, with more room.
            cut = isinstance(exc, TruncatedResponseError)
            problem = "cut off at the length limit" if cut else "not valid JSON"
            again = _second_try(routed, max_tokens, problem)
            self.budget.charge_repair()
            reserve(again)
            _log.warning("%s: answer was %s; asking once more", spec.id, problem)
            self._publish(
                EventType.WARNING,
                f"{spec.id}: answer was {'truncated' if cut else problem}; "
                "asking once for a concise version",
                step_id,
            )
            response = call(again)
        self.budget.record_usage(response.usage)
        self._publish(
            EventType.LLM_CALL_FINISHED,
            f"{spec.id}: {response.provider}/{response.model}",
            step_id,
            agent=spec.id,
            provider=response.provider,
            model=response.model,
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
            usage_complete=response.usage.complete,
            latency_s=round(response.latency_s, 3),
            attempts=response.attempts,
            schema_enforced=response.schema_enforced,
        )
        if response.fallback_from:
            self._publish(
                EventType.PROVIDER_FALLBACK,
                f"{spec.id}: {response.fallback_from} unavailable; "
                f"used fallback {response.provider}/{response.model}",
                step_id,
                agent=spec.id,
                **{"from": response.fallback_from, "to": response.provider},
            )
        return response

    def _publish(self, kind: EventType, message: str, step_id: str | None, **data: Any) -> None:
        self.events.publish(
            Event(type=kind, run_id=self.run_id, step_id=step_id, message=message, data=data)
        )

    def complete_structured(
        self,
        spec: AgentSpec,
        request: CompletionRequest,
        schema: type[ModelT],
        *,
        step_id: str | None = None,
        validation_context: dict[str, Any] | None = None,
        avoid_model: str | None = None,
    ) -> StructuredResult[ModelT]:
        """Structured output with repairs, each re-ask charged to the run budget."""
        step_id = step_id or self.step_id
        return run_structured(
            lambda r: self.complete(spec, r, step_id=step_id, avoid_model=avoid_model),
            request.model_copy(update={"metadata": {**request.metadata, "agent": spec.id}}),
            schema,
            max_repairs=spec.limits.max_repairs,
            on_repair=self.budget.charge_repair,
            validation_context=validation_context,
        )

    # ------------------------------------------------------------------ #
    # Research tools
    # ------------------------------------------------------------------ #
    def search_tools(self, spec: AgentSpec) -> list[str]:
        """Ids of the configured search tools this agent may use."""
        if self.tools is None:
            return []
        return [tool.spec.id for tool in self.tools.allowed(spec.allowed_tools)]

    def search(self, spec: AgentSpec, query: str, *, limit: int = 3) -> list[Evidence]:
        """Run ``query`` on every search tool the agent may use. Returns the new evidence.

        A failing tool is recorded as a warning event and skipped: research degrades
        to fewer sources, never to a crashed step. Budget exhaustion propagates.
        """
        self.cancel_token.raise_if_cancelled()
        found: list[Evidence] = []
        for tool in self.tools.allowed(spec.allowed_tools) if self.tools else []:
            self.budget.charge_tool_call()
            try:
                results = tool.search(query, limit=limit)
            except ToolError as exc:
                self._publish(
                    EventType.WARNING,
                    redact(f"{spec.id}: {tool.spec.id} search failed: {exc}"),
                    self.step_id,
                )
                continue
            self.evidence.add(results)
            found.extend(results)
            self._publish(
                EventType.TOOL_CALL_FINISHED,
                f"{spec.id}: {tool.spec.id} returned {len(results)} result(s)",
                self.step_id,
                agent=spec.id,
                tool=tool.spec.id,
                results=len(results),
            )
        return found
