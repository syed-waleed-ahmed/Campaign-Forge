"""Two people at once: one works with a campaign or a brand that the other one deletes."""

from __future__ import annotations

import contextlib
import copy
import sqlite3
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.domain.brand import BrandProfile
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import ConflictError, NotFoundError
from campaign_forge.providers import FakeProvider
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.services import Platform
from campaign_forge.storage import CampaignStore, Database
from campaign_forge.storage.brand_checks import BrandCheckStore
from campaign_forge.storage.ownership import CAMPAIGN_TABLES

from .test_campaigns import BRIEF, ME, _email, _generate, _platform

NUMBERS = b"date,channel,clicks,utm_content\n2026-12-01,Email,5,email-1-v1\n"
#: Something that a person does with the emails of a campaign.
Work = Callable[[Platform, str, str], object]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(
        tmp_path,
        background=True,
        webhook_url="https://hooks.example.com/campaigns",
        webhook_secret="whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw",
    )
    yield built
    built.close()


def _campaign(platform: Platform) -> str:
    """A campaign with a brand and its texts."""
    with contextlib.suppress(ConflictError):
        platform.brands.create(ME, BrandProfile(name="EcoSip", voice="Plain."))
    made = platform.campaigns.create(
        ME, name="Summer", workflow="email-sequence", brief=BRIEF, brand_id="ecosip"
    )
    _generate(platform, made.id)
    assert platform.runs.wait(30)
    platform.campaigns.view(ME, made.id)
    return made.id


def _look(platform: Platform, campaign_id: str, item_id: str) -> object:
    return platform.campaigns.content(ME, campaign_id, item_id)


def _plan(platform: Platform, campaign_id: str, item_id: str) -> object:
    return platform.campaigns.plan(ME, campaign_id)


def _edit(platform: Platform, campaign_id: str, item_id: str) -> object:
    content = platform.campaigns.content(ME, campaign_id, item_id)
    data = copy.deepcopy(content.version.artifact.data)
    data["emails"][0]["subject"] = "Another subject"
    return platform.campaigns.edit(ME, campaign_id, item_id, base=1, data=data)


def _results(platform: Platform, campaign_id: str, item_id: str) -> object:
    return platform.results.view(ME, campaign_id)


def _ask(platform: Platform, campaign_id: str, item_id: str) -> object:
    platform.assistant.ask(ME, campaign_id, "What was measured?")
    return platform.assistant.runs.wait(30)


def _send(platform: Platform, campaign_id: str, item_id: str) -> object:
    return platform.webhooks.send(ME, campaign_id, item_id, 1)


@pytest.mark.parametrize("work", [_look, _plan, _edit, _results, _ask, _send])
def test_a_campaign_can_go_at_every_moment_of_somebody_elses_work(
    platform: Platform, monkeypatch: pytest.MonkeyPatch, work: Work
) -> None:
    """Before each access to the database. Either the work is done, or the campaign is not
    found. Nothing of the campaign stays behind."""
    source = _campaign(platform)
    in_turn = _before_each_access(monkeypatch)
    for number in range(1, 100):
        campaign_id = platform.manager.duplicate(ME, source, texts=True).id
        item_id = _email(platform.campaigns.view(ME, campaign_id)).item.id
        platform.launch.approve(ME, campaign_id, item_id, version=1)
        platform.results.add(ME, campaign_id, name="email.csv", data=NUMBERS)
        with contextlib.suppress(NotFoundError):
            in_turn(
                number,
                lambda gone=campaign_id: platform.manager.delete(ME, gone),
                lambda gone=campaign_id, item=item_id: work(platform, gone, item),
            )
        with contextlib.suppress(NotFoundError):
            platform.campaigns.view(ME, campaign_id)
            break  # the work was over before the campaign had to go
        assert _rows_of(platform, campaign_id) == {}
    assert number > 5


def _before_each_access(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[int, Callable[[], object], Callable[[], object]], object]:
    """``(number, action, work)``: do ``work``, and ``action`` before its access ``number``."""
    waiting: list[Callable[[], object]] = []
    left = 0

    def watched(original: Any) -> Any:
        @contextlib.contextmanager
        def access(self: Database, **options: Any) -> Iterator[sqlite3.Connection]:
            nonlocal left
            left -= 1
            if left == 0:
                waiting.pop()()
            with original(self, **options) as conn:
                yield conn

        return access

    monkeypatch.setattr(Database, "read", watched(Database.read))
    monkeypatch.setattr(Database, "write", watched(Database.write))

    def run(number: int, action: Callable[[], object], work: Callable[[], object]) -> object:
        nonlocal left
        waiting[:] = [action]
        left = number
        try:
            return work()
        finally:
            left = 0

    return run


def _rows_of(platform: Platform, campaign_id: str) -> dict[str, int]:
    """How many rows of the campaign are in each table."""
    with contextlib.closing(sqlite3.connect(platform.settings.memory_db)) as conn:
        counts = {
            table: conn.execute(
                f"SELECT count(*) FROM {table} WHERE campaign_id = ?", (campaign_id,)
            ).fetchone()[0]
            for table in CAMPAIGN_TABLES
            if table != "content_versions"  # it has the id of the item only
        }
    return {table: count for table, count in counts.items() if count}


@pytest.mark.parametrize(
    "store, name, start",
    [
        (
            CampaignStore,
            "link_run",
            lambda p, c: p.campaigns.generate(ME, c, revision=1, fresh=True),
        ),
        (BrandCheckStore, "add", lambda p, c: p.brand_checks.start(ME, c)),
    ],
    ids=["a run", "a brand check"],
)
def test_a_campaign_stays_when_a_run_is_just_starting(
    platform: Platform,
    monkeypatch: pytest.MonkeyPatch,
    store: type,
    name: str,
    start: Callable[[Platform, str], object],
) -> None:
    """The run was noted and did not execute yet, so the campaign was deleted. Then it executed
    all the same, for nothing, and its record with the brief stayed for good."""
    campaign_id = _campaign(platform)
    note = getattr(store, name)
    refused = []

    def noted(self: Any, *args: Any, **options: Any) -> None:
        note(self, *args, **options)
        with pytest.raises(ConflictError, match="A run is active"):
            platform.manager.delete(ME, campaign_id)
        refused.append(campaign_id)

    monkeypatch.setattr(store, name, noted)
    start(platform, campaign_id)
    assert platform.runs.wait(30) and refused == [campaign_id]
    assert platform.campaigns.view(ME, campaign_id).content
    platform.manager.delete(ME, campaign_id)
    assert platform.runs.runs(scope=ME).runs == []


@pytest.mark.parametrize("background", [True, False], ids=["server", "demo"])
def test_a_run_that_cannot_be_noted_does_not_start(tmp_path: Path, background: bool) -> None:
    model = FakeProvider(offline_responder)
    platform = _platform(tmp_path, background=background)
    platform.engine.router.add_provider("fake", model)
    with contextlib.closing(platform):
        campaign_id = _campaign(platform)
        before = len(model.requests)
        campaign = platform.campaigns.view(ME, campaign_id).campaign
        definition = platform.campaigns._definition(campaign)
        platform.manager.delete(ME, campaign_id)
        with pytest.raises(NotFoundError):
            platform.campaigns.start_run(
                ME, campaign, definition, {"brief": BRIEF.brief()}, brands={}, after=None
            )
        assert platform.runs.wait(30)
        assert len(model.requests) == before and platform.runs.runs(scope=ME).runs == []


def test_a_brand_can_go_while_the_model_checks_it(platform: Platform) -> None:
    campaign_id = _campaign(platform)
    asked, go_on = threading.Event(), threading.Event()

    def slowly(request: CompletionRequest) -> str:
        asked.set()
        assert go_on.wait(30)
        return offline_responder(request)

    platform.engine.router.add_provider("fake", FakeProvider(slowly))
    platform.brand_checks.start(ME, campaign_id)
    assert asked.wait(30)
    platform.brands.delete(ME, "ecosip")
    report = platform.brand_checks.report(ME, campaign_id)
    assert (report.brand, report.running, report.rules) == (None, False, ())
    go_on.set()
    assert platform.runs.wait(30)
    assert platform.brand_checks.report(ME, campaign_id).verdict is None
    with pytest.raises(ConflictError, match="no brand"):
        platform.brand_checks.start(ME, campaign_id)
    # Its texts are still there, and the next brand with this name is not judged by the old one.
    platform.brands.create(ME, BrandProfile(name="EcoSip", voice="Loud!"))
    verdict = platform.brand_checks.report(ME, campaign_id).verdict
    assert verdict is not None and verdict.brand_changed
