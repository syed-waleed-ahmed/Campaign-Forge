"""The brand check of a campaign, rule by rule (ADR-055).

What code can decide (words and required sentences) is looked at again every time, without a
model call. The voice and the guidelines are judged by a model, in the campaign's own run or
in a check that a person starts. Its verdict stays readable after a text or the brand has
changed, and then it says so.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from ..agents.brand_rules import CheckedText, RuleKind, RuleStatus, check_rules
from ..agents.library.brand import CHECKED_KINDS
from ..agents.schemas import BRAND_CHECK_KIND, BrandCheck, JudgedRule
from ..domain.artifacts import Artifact
from ..domain.brand import BrandProfile
from ..domain.campaign import Campaign
from ..domain.scope import Scope
from ..exceptions import ConflictError, RunStoreError
from ..memory.base import StoredBrand
from ..orchestration.brand_tasks import brand_check
from ..orchestration.engine import new_run_id
from ..orchestration.state import RunRecord, RunStatus, StepStatus
from ..storage import BrandCheckStore
from .campaigns import CampaignService, CampaignView, Content
from .runs import RunService

#: What a check uses when the first answer can be read.
EXPECTED_CALLS = 1
#: How many runs are searched for the last verdict.
_LOOK_BACK = 10
_STOPPED = "The server stopped during the check."


@dataclass(frozen=True)
class RulePlace:
    """A place where a rule is broken. An empty ``path`` is the whole text."""

    content: Content
    path: str
    quote: str


@dataclass(frozen=True)
class RuleReport:
    """What code found for one rule of the brand."""

    kind: RuleKind
    rule: str
    where: str
    status: RuleStatus
    places: tuple[RulePlace, ...]


@dataclass(frozen=True)
class Verdict:
    """What the model said last, for the guidelines that the brand has now.

    The offline demo does not judge. A ``simulated`` one only shows where a verdict will be.
    """

    rules: tuple[JudgedRule, ...]
    #: 1 (another brand) to 5 (unmistakably this one).
    voice: int | None
    notes: tuple[str, ...]
    #: The titles of the texts it read.
    texts: tuple[str, ...]
    checked_at: datetime
    simulated: bool
    #: The titles of the texts that are new or have changed since.
    changed: tuple[str, ...]
    brand_changed: bool


@dataclass(frozen=True)
class BrandReport:
    campaign: Campaign
    #: Missing if the campaign has no brand, or if it was deleted.
    brand: StoredBrand | None
    rules: tuple[RuleReport, ...] = ()
    verdict: Verdict | None = None
    #: Whether there is a text to check.
    can_check: bool = False
    running: bool = False
    #: Why the last check that a person started has no result.
    problem: str | None = None


class BrandChecker:
    def __init__(
        self, store: BrandCheckStore, campaigns: CampaignService, runs: RunService
    ) -> None:
        self._store = store
        self._campaigns = campaigns
        self._runs = runs

    def report(self, scope: Scope, campaign_id: str) -> BrandReport:
        """The rules of the brand and what the newest texts make of them. No model call."""
        view = self._campaigns.view(scope, campaign_id)
        if view.brand is None:
            return BrandReport(view.campaign, None)
        texts = _texts(view)
        running, problem = self._last_check(scope, campaign_id)
        return BrandReport(
            view.campaign,
            view.brand,
            rules=_rules(view.brand.profile, texts),
            verdict=self._verdict(scope, campaign_id, view.brand.profile, _asked(texts)),
            can_check=bool(texts),
            running=running,
            problem=problem,
        )

    def start(self, scope: Scope, campaign_id: str) -> None:
        """Let the model judge the newest texts again.

        Raises:
            ConflictError: without a brand or a text, or while a check is executing.
            CapacityError: if too many runs are executing.
        """
        view = self._campaigns.view(scope, campaign_id)
        if view.brand is None:
            raise ConflictError("This campaign has no brand to check against.")
        asked = _asked(_texts(view))
        if not asked:
            raise ConflictError("This campaign has no text to check yet.")
        newest = self._store.newest(scope, campaign_id)
        if newest is not None and self._is_running(scope, newest):
            raise ConflictError("A brand check is running already.")
        run_id = new_run_id()
        inputs = {name: text.version.artifact for name, text in asked.items()}
        try:
            self._runs.start(
                brand_check(),
                {"brand": view.brand.profile, **inputs},
                scope=scope,
                run_id=run_id,
                note=lambda: self._store.add(scope, campaign_id, run_id, after=newest),
            )
        except Exception:
            self._store.remove(scope, run_id)
            raise

    def _last_check(self, scope: Scope, campaign_id: str) -> tuple[bool, str | None]:
        """Whether a check executes now, and what stopped the last one."""
        run_id = self._store.newest(scope, campaign_id)
        if run_id is None:
            return False, None
        # In this order: a run that has ended made its last checkpoint before.
        if self._is_running(scope, run_id):
            return True, None
        record = self._record(scope, run_id)
        if record is not None and record.status is RunStatus.COMPLETED:
            return False, None
        error = self._runs.error(run_id, scope=scope)
        # A record that still says "running" is written by no server any more. The reason of
        # that status is a note such as "resumed".
        if record is not None and record.status is not RunStatus.RUNNING:
            step = next(iter(record.steps.values()))
            error = error or step.error or record.status_reason
        return False, error or _STOPPED

    def _is_running(self, scope: Scope, run_id: str) -> bool:
        return self._runs.runs_elsewhere(run_id) or self._runs.is_running(run_id, scope=scope)

    def _verdict(
        self, scope: Scope, campaign_id: str, brand: BrandProfile, asked: Mapping[str, Content]
    ) -> Verdict | None:
        for run_id in self._store.runs(scope, campaign_id, limit=_LOOK_BACK):
            record = self._record(scope, run_id)
            if record is not None and (found := _found(record)):
                return _compare(*found, brand, asked)
        return None

    def _record(self, scope: Scope, run_id: str) -> RunRecord | None:
        try:
            return self._runs.record(run_id, scope=scope)
        except RunStoreError:  # a record that cannot be read has no verdict to show
            return None


def _texts(view: CampaignView) -> list[Content]:
    kinds = set(CHECKED_KINDS.values())
    return [content for content in view.content if content.item.kind in kinds]


def _asked(texts: list[Content]) -> dict[str, Content]:
    """The texts that a check reads, by the name of its input: one of each kind."""
    of_kind: dict[str, Content] = {}
    for text in texts:
        of_kind.setdefault(text.item.kind, text)
    return {name: of_kind[kind] for name, kind in CHECKED_KINDS.items() if kind in of_kind}


def _rules(brand: BrandProfile, texts: list[Content]) -> tuple[RuleReport, ...]:
    by_id = {text.item.id: text for text in texts}
    checked = [
        CheckedText(text.item.id, text.item.kind, text.version.artifact.data) for text in texts
    ]
    return tuple(
        RuleReport(
            result.kind,
            result.rule,
            result.where,
            result.status,
            tuple(RulePlace(by_id[p.text], p.path, p.quote) for p in result.places),
        )
        for result in check_rules(brand, checked)
    )


def _found(record: RunRecord) -> tuple[BrandCheck, dict[str, Artifact], datetime, bool] | None:
    """The brand check in a run, what it read, when, and whether the offline demo made it."""
    for step in record.definition.steps:
        state = record.steps[step.id]
        result = record.resolve(f"step:{step.id}")
        if (
            result is None
            or result.kind != BRAND_CHECK_KIND
            or state.status is not StepStatus.SUCCEEDED
        ):
            continue
        read = {name: record.resolve(ref) for name, ref in step.inputs.items()}
        return (
            result.as_model(BrandCheck),
            {name: artifact for name, artifact in read.items() if artifact is not None},
            state.finished_at or record.updated_at,
            result.produced_by.provider == "fake",
        )
    return None


def _compare(
    check: BrandCheck,
    read: Mapping[str, Artifact],
    checked_at: datetime,
    simulated: bool,
    brand: BrandProfile,
    asked: Mapping[str, Content],
) -> Verdict:
    said = {} if simulated else {(rule.kind, rule.rule): rule for rule in check.judged}
    rules = [
        *(JudgedRule(kind="always", rule=rule) for rule in brand.guidelines),
        *(JudgedRule(kind="never", rule=rule) for rule in brand.avoid),
    ]
    changed = [
        text.title
        for name, text in asked.items()
        if name not in read or read[name].data != text.version.artifact.data
    ]
    score = None if simulated else check.tone_score
    return Verdict(
        rules=tuple(said.get((rule.kind, rule.rule), rule) for rule in rules),
        voice=None if score is None else round(score * 4) + 1,
        notes=() if simulated else tuple(check.tone_notes),
        texts=tuple(text.title for name, text in asked.items() if name in read),
        checked_at=checked_at,
        simulated=simulated,
        changed=tuple(changed),
        brand_changed=read["brand"].as_model(BrandProfile).fingerprint() != brand.fingerprint(),
    )
