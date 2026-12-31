"""``evals/repeat_campaigns.py``: campaigns over several days, with the offline demo as model."""

from __future__ import annotations

import _thread
import json
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import TokenUsage
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    ProviderAuthError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
)
from campaign_forge.orchestration import JsonFileRunStore, RunRecord
from campaign_forge.providers import CompletionRequest, CompletionResponse, FakeProvider

from .sdk_http import http as httpx

#: What the demo needs for one campaign of the default briefs.
CALLS = 14
NOON = datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)

Start = Callable[..., tuple[int, str]]


@pytest.fixture
def script(scripts: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    module = scripts("repeat_campaigns")
    monkeypatch.setattr(module, "commit", lambda: "abc1234")
    monkeypatch.setattr(module, "digest_of_program", lambda: "f00d")
    return module


@pytest.fixture
def start(script: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Start:
    """One start of the script: its exit code and what it printed."""

    def run(*options: str, now: datetime = NOON, live: bool = True) -> tuple[int, str]:
        mode = ["--live"] if live else []
        code = script.main(
            ["--provider", "fake", "--folder", str(tmp_path), *mode, *options], now=lambda: now
        )
        return code, capsys.readouterr().out

    return run


def _state(folder: Path) -> dict[str, Any]:
    return dict(json.loads((folder / "fake.json").read_text(encoding="utf-8")))


def _campaigns(folder: Path, series: int = -1) -> list[tuple[str, int, bool, bool]]:
    return [
        (c["brief"], c["repetition"], c["in_one_go"], c["result"]["passed"])
        for c in _state(folder)["series"][series]["campaigns"]
    ]


def _answers(script: Any, monkeypatch: pytest.MonkeyPatch, at: int, error: BaseException) -> None:
    """The demo raises ``error`` in the place of its answer number ``at``, once."""
    sent = 0

    def respond(request: CompletionRequest) -> str:
        nonlocal sent
        sent += 1
        if sent == at:
            raise error
        return offline_responder(request)

    monkeypatch.setattr(script, "offline_responder", respond)


def test_a_dry_run_says_what_it_would_cost_and_writes_nothing(start: Start, tmp_path: Path) -> None:
    for options in ([], ["--dry-run"]):
        code, said = start(*options, live=False)
        assert code == 0
        assert "3 briefs x 3 repetitions. 0 campaigns are there, 9 are missing" in said
        assert "about 171 requests" in said  # 9 campaigns of 14 requests, and a third for repairs
        assert "This start may send 40 requests" in said and "Nothing was sent." in said
    assert list(tmp_path.iterdir()) == []


def test_every_start_goes_on_until_the_plan_is_done(start: Start, tmp_path: Path) -> None:
    code, said = start()
    assert code == 1
    assert "may take 14 requests, and this start has 12 left" in said
    assert "The limit of a start is 40 (--max-calls). Go on at any time." in said
    # Every brief has its turn before one gets a second.
    first = [("baseline-ecommerce", 1, True, True), ("baseline-b2b-saas", 1, True, True)]
    assert _campaigns(tmp_path) == first
    assert _state(tmp_path)["calls"] == {"2027-03-01": 2 * CALLS}

    code, said = start("--max-calls", "200")
    assert code == 0 and "COMPLETE" in said
    done = _campaigns(tmp_path)
    assert done[:2] == first and len(done) == len({place[:2] for place in done}) == 9
    assert len(_state(tmp_path)["series"]) == 1

    assert start("--max-calls", "200")[0] == 0  # nothing is left to do
    assert _state(tmp_path)["calls"] == {"2027-03-01": 9 * CALLS}
    # More of the same is no new series, and the plan is remembered.
    assert start("--repetitions", "4", "--only", "minimal-input")[0] == 1
    assert "1 briefs x 4 repetitions" in start(live=False)[1]
    assert len(_state(tmp_path)["series"]) == 1


def test_the_limit_of_a_day_counts_every_start_of_it(start: Start, tmp_path: Path) -> None:
    day = ["--max-calls", "25", "--max-calls-per-day", "35"]
    assert "The limit of a start is 25" in start(*day)[1]
    said = start(*day)[1]
    assert "This start may send 21 requests" in said and "baseline-b2b-saas 1: pass" in said
    assert "The limit of a day is 35 (--max-calls-per-day)" in said
    assert "(2027-03-02 00:00 UTC)" in said
    assert len(_campaigns(tmp_path)) == 2
    assert "long-description 1: pass" in start(*day, now=NOON + timedelta(days=1))[1]
    assert _state(tmp_path)["calls"] == {"2027-03-01": 2 * CALLS, "2027-03-02": CALLS}


def test_a_quota_of_the_last_24_hours_does_not_begin_again_at_midnight(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As at Groq, which has no hour at which a day begins."""
    monkeypatch.setitem(script.ALLOWANCES, "fake", script.Allowance(1e9, 2 * CALLS, None))
    monkeypatch.setattr(script, "REPAIRS", 1.0)  # two campaigns are exactly the limit
    late = datetime(2027, 3, 1, 23, 30, tzinfo=timezone.utc)
    said = start(now=late)[1]
    assert "and in the last 24 hours 0 of 28 are used" in said
    assert "The limit is 28 in 24 hours (--max-calls-per-day)." in said
    assert "(2027-03-03 00:00 UTC)" in said  # the hour from 23:00 is over then for 24 hours
    noted = {"2027-03-01T23": 2 * CALLS}
    assert _state(tmp_path)["calls"] == noted

    for later in (timedelta(hours=1), timedelta(hours=24, minutes=29)):
        said = start(now=late + later)[1]
        assert "This start may send 0 requests" in said
        assert "and in the last 24 hours 28 of 28 are used" in said
        assert "(2027-03-03 00:00 UTC)" in said
    assert _state(tmp_path)["calls"] == noted
    said = start(now=late + timedelta(hours=24, minutes=30))[1]
    assert "This start may send 28 requests" in said and "long-description 1: pass" in said


def test_a_quota_of_the_last_24_hours_comes_back_hour_by_hour(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = script.Allowance(1e9, 2 * CALLS, None)
    monkeypatch.setitem(script.ALLOWANCES, "fake", groq)
    monkeypatch.setattr(script, "REPAIRS", 1.0)
    one = ["--max-calls", str(CALLS)]
    start(*one, now=NOON.replace(hour=10, minute=30))
    said = start(*one, now=NOON.replace(hour=15, minute=30))[1]
    assert _state(tmp_path)["calls"] == {"2027-03-01T10": CALLS, "2027-03-01T15": CALLS}
    # The next campaign fits when the first one of the two is 24 hours ago.
    assert "this start has 0 left. The limit is 28 in 24 hours" in said
    assert "(2027-03-02 11:00 UTC)" in said
    assert "This start may send 14 requests" in start(now=NOON + timedelta(hours=23), live=False)[1]
    # A state can have a whole day from the time before hours were noted. It counts as one.
    day = {"2027-03-01": 5}
    assert script.used_of(groq, day, datetime(2027, 3, 2, 23, 59, tzinfo=timezone.utc)) == 5
    assert script.used_of(groq, day, datetime(2027, 3, 3, tzinfo=timezone.utc)) == 0


@pytest.mark.parametrize("name", ["--max-calls", "--max-calls-per-day"])
def test_a_limit_below_one_campaign_is_not_worth_waiting_for(start: Start, name: str) -> None:
    assert f"Allow at least 19 with {name}." in start(name, "10")[1]


def test_a_campaign_begins_only_if_the_most_expensive_one_so_far_fits(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One that meets the limit of a start is left out of the costs in the report."""
    monkeypatch.setattr(script, "REPAIRS", 1.0)  # the estimate is what the demo needs
    first = True

    def respond(request: CompletionRequest) -> str:
        nonlocal first
        if first and request.metadata.get("agent") == "copywriter":
            first = False
            return "no"  # the writer is asked again
        return offline_responder(request)

    monkeypatch.setattr(script, "offline_responder", respond)
    code, said = start("--max-calls", str(2 * CALLS + 1))
    assert code == 1
    assert [c["requests"] for c in _state(tmp_path)["series"][0]["campaigns"]] == [CALLS + 1]
    assert f"may take {CALLS + 1} requests, and this start has {CALLS} left" in said
    assert "The limit of a start is 29 (--max-calls)." in said


def test_a_wait_for_the_pace_uses_up_no_time_of_a_step(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One request in five minutes, on a clock that jumps instead of waiting."""
    moment = 0.0

    def sleep(seconds: float) -> None:
        nonlocal moment
        moment += seconds

    calls = script.Calls
    monkeypatch.setattr(script, "Calls", lambda *a: calls(*a, sleep=sleep, clock=lambda: moment))
    slow = script.Allowance(0.2, 1_000, 0)
    monkeypatch.setitem(script.ALLOWANCES, "fake", slow)
    code, said = start("--only", "minimal-input", "--repetitions", "1")
    assert code == 0 and "minimal-input 1: pass" in said
    assert moment > 3600  # more than a step and the whole campaign may take

    # The time that a step does take goes on counting.
    one = script.Calls(2, slow, script.Ledger(tmp_path / "pace.json"), lambda: NOON)
    began = one.clock()
    one()
    one()
    moment += 7
    assert (one.clock(), moment) == (began + 7, 3900 + 300 + 7)


def test_a_campaign_that_meets_the_limit_goes_on_in_the_next_start(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "expected_calls", lambda *_: 1)  # a wrong estimate
    code, said = start("--max-calls", "10")
    assert code == 1 and "No request is left. The limit of a start is 10" in said
    assert _campaigns(tmp_path) == []
    begun = _state(tmp_path)["series"][0]["begun"]
    assert (begun["brief"], begun["repetition"], begun["starts"]) == ("baseline-ecommerce", 1, 1)
    assert "`baseline-ecommerce` 1 (begun)" in (tmp_path / "report.md").read_text("utf-8")

    said = start("--max-calls", "10")[1]
    assert f"baseline-ecommerce 1: goes on ({begun['run_id']})" in said
    assert _campaigns(tmp_path) == [("baseline-ecommerce", 1, False, True)]
    # The steps that were done are not written again.
    assert _state(tmp_path)["calls"]["2027-03-01"] < 2 * CALLS


@pytest.mark.parametrize("saves", [0, 3, 9])
def test_a_start_that_is_killed_loses_no_campaign(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, saves: int
) -> None:
    """Killed after some checkpoints. What is on the disk is all that the next start has."""

    class Killed(BaseException):
        pass

    class Store(JsonFileRunStore):
        left = saves

        def save(self, record: RunRecord) -> None:
            if self.left == 0:
                raise Killed
            self.left -= 1
            super().save(record)

    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(script, "JsonFileRunStore", Store)
        start("--only", "minimal-input", "--repetitions", "1")
    for thread in threading.enumerate():  # a real kill ends them too
        if thread.name.startswith("cf-"):
            thread.join(10)
    assert _campaigns(tmp_path) == []
    code, said = start()
    assert code == 0 and "minimal-input 1: goes on" in said
    assert _campaigns(tmp_path) == [("minimal-input", 1, False, True)]
    report = (tmp_path / "report.md").read_text("utf-8")
    assert "1 of the campaigns stopped and went on in a later start." in report
    assert "| Tokens | 0 | - | - |" in report


def test_a_campaign_that_was_over_when_the_script_was_killed_is_only_noted(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def killed(*_: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(script, "score_run", killed)
        code, said = start("--only", "minimal-input", "--repetitions", "1")
        assert code == 130 and "Interrupted. The next start goes on from here." in said
    assert start()[0] == 0
    assert _state(tmp_path)["calls"] == {"2027-03-01": CALLS}  # nothing was asked for again


def test_no_request_leaves_after_an_interrupt(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The steps that are being written go on in their threads, and the critic is next."""
    answered = threading.Event()
    asked: list[str] = []

    def respond(request: CompletionRequest) -> str:
        agent = str(request.metadata.get("agent"))
        asked.append(agent)
        if agent == "copywriter" and not answered.is_set():
            _thread.interrupt_main()  # Ctrl+C while this request waits for its answer
            answered.wait(30)
        return offline_responder(request)

    monkeypatch.setattr(script, "offline_responder", respond)
    code, said = start("--only", "minimal-input", "--repetitions", "1")
    assert code == 130 and "Interrupted. The next start goes on from here." in said
    noted, before = _state(tmp_path)["calls"], list(asked)
    answered.set()
    for thread in threading.enumerate():
        if thread.name.startswith("cf-"):
            thread.join(10)
    assert (asked, _state(tmp_path)["calls"]) == (before, noted)

    code, said = start()
    assert code == 0 and "minimal-input 1: goes on" in said
    assert _campaigns(tmp_path) == [("minimal-input", 1, False, True)]


@pytest.mark.parametrize(
    ("error", "said_too"),
    [
        (
            QuotaExhaustedError("Limit reached: requests per day.", resume_after=34),
            ("QUOTA USED UP at fake.", "(2027-03-02 00:00 UTC)", "requests per day"),
        ),
        (
            RateLimitedError("Slow down.", retry_after=7200),
            ("fake asks to wait.", "(2027-03-01 14:00 UTC)", "Slow down."),
        ),
    ],
)
def test_a_provider_without_quota_ends_the_start(
    script: Any,
    start: Start,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    said_too: tuple[str, ...],
) -> None:
    _answers(script, monkeypatch, 5, error)
    code, said = start("--only", "minimal-input", "--repetitions", "1")
    assert code == 1
    for words in said_too:
        assert words in said
    assert _campaigns(tmp_path) == []  # it did not fail, it waits
    assert start(now=NOON + timedelta(days=1))[0] == 0
    assert _campaigns(tmp_path) == [("minimal-input", 1, False, True)]


def test_a_failed_campaign_counts(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def respond(request: CompletionRequest) -> str:
        return "no" if request.metadata.get("agent") == "copywriter" else offline_responder(request)

    monkeypatch.setattr(script, "offline_responder", respond)
    code, said = start("--only", "minimal-input", "--repetitions", "2", "--max-calls", "200")
    assert code == 0 and said.count("FAIL") == 2
    assert [passed for *_, passed in _campaigns(tmp_path)] == [False, False]
    report = (tmp_path / "report.md").read_text("utf-8")
    assert "- Campaigns: 2, of which 0 passed and 2 failed." in report
    assert "| `completed` | yes | 2 of 2 |" in report
    assert "| `minimal-input` | 0 of 2 |" in report


@pytest.mark.parametrize(
    "error",
    [ProviderUnavailableError("503 overloaded"), ProviderTimeoutError("No answer in 60 seconds.")],
)
def test_a_provider_that_is_not_available_is_no_failed_campaign(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    sent = 0

    def respond(request: CompletionRequest) -> str:
        nonlocal sent
        sent += 1
        if sent >= CALLS + 6:  # from the middle of the second campaign on
            raise error
        return offline_responder(request)

    with monkeypatch.context() as patch:
        patch.setattr(script, "offline_responder", respond)
        code, said = start("--max-calls", "200")
    assert code == 1 and "FAIL" not in said and "long-description 1: begins" not in said
    assert "The campaign is not finished. The next start goes on with it." in said
    assert "fake WAS NOT AVAILABLE" in said and str(error) in said
    assert _campaigns(tmp_path) == [("baseline-ecommerce", 1, True, True)]
    begun = _state(tmp_path)["series"][0]["begun"]
    assert (begun["brief"], begun["repetition"], begun["starts"]) == ("baseline-b2b-saas", 1, 1)
    assert "- Campaigns: 1, of which 1 passed and 0 failed." in (tmp_path / "report.md").read_text(
        "utf-8"
    )

    code, said = start("--max-calls", "200")
    assert code == 0 and f"baseline-b2b-saas 1: goes on ({begun['run_id']})" in said
    done = _campaigns(tmp_path)
    assert done[1] == ("baseline-b2b-saas", 1, False, True) and len(done) == 9
    assert all(passed for *_, passed in done)


def test_a_campaign_that_lost_a_step_to_the_provider_is_written_again(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The step can be left out, so the campaign is complete, and it cannot go on."""

    def respond(request: CompletionRequest) -> str:
        if request.metadata.get("agent") == "art_director":
            raise ProviderTimeoutError("No answer in 60 seconds.")
        return offline_responder(request)

    with monkeypatch.context() as patch:
        patch.setattr(script, "offline_responder", respond)
        code, said = start("--only", "minimal-input", "--repetitions", "1")
    assert code == 1 and "fake WAS NOT AVAILABLE (visuals)" in said
    assert "The campaign is not counted. The next start writes it again." in said
    series = _state(tmp_path)["series"][0]
    assert (series["campaigns"], series["begun"]) == ([], None)

    code, said = start()
    assert code == 0 and "minimal-input 1: begins" in said
    assert _campaigns(tmp_path) == [("minimal-input", 1, True, True)]


def test_a_start_without_any_answer_measures_nothing(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: CompletionRequest) -> str:
        raise ProviderAuthError("The key was refused.")

    monkeypatch.setattr(script, "offline_responder", refuse)
    code, said = start("--max-calls", "200")
    assert code == 1 and "NOT COUNTED" in said and "The key was refused." in said
    series = _state(tmp_path)["series"][0]
    assert (series["campaigns"], series["begun"]) == ([], None)


def test_a_provider_that_reports_no_tokens_stops_the_series(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its campaigns would all be lost, each after it has used its requests."""

    class Silent(FakeProvider):
        def complete(self, request: CompletionRequest) -> CompletionResponse:
            return super().complete(request).model_copy(update={"usage": TokenUsage.unreported()})

    monkeypatch.setattr(script, "FakeProvider", Silent)
    for _ in range(2):  # the second start says it again and asks nothing
        code, said = start("--max-calls", "200")
        assert code == 1 and "NOT COUNTED: fake answered, but it reported no tokens" in said
        assert "no request got an answer" not in said
        series = _state(tmp_path)["series"][0]
        assert (series["campaigns"], series["begun"]["brief"]) == ([], "baseline-ecommerce")
        assert _state(tmp_path)["calls"] == {"2027-03-01": CALLS}


def test_another_setup_begins_a_series_of_its_own(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start()
    monkeypatch.setattr(script, "commit", lambda: "def5678")
    said = start(live=False, now=NOON + timedelta(days=1))[1]
    assert "NEW SERIES" in said and "commit: abc1234 -> def5678." in said
    assert "0 campaigns are there, 9 are missing" in said
    assert len(_state(tmp_path)["series"]) == 1  # that was a dry run
    start(now=NOON + timedelta(days=1))
    assert [len(_campaigns(tmp_path, series)) for series in (0, 1)] == [2, 2]
    report = (tmp_path / "report.md").read_text("utf-8")
    assert report.index("commit def5678") < report.index("commit abc1234")  # the newest first

    monkeypatch.setattr(script, "commit", lambda: "abc1234")
    assert "2 campaigns are there" in start(live=False)[1]  # back at the old one


def test_the_setup_has_the_models_the_prompts_and_the_program(
    script: Any, start: Start, tmp_path: Path
) -> None:
    start()
    setup = _state(tmp_path)["series"][0]["setup"]
    assert setup["workflow"].startswith("full-campaign@") and setup["model (strong)"]
    assert "copywriter 2" in setup["prompts"] and "critic " in setup["prompts"]
    assert (setup["commit"], setup["files"]) == ("abc1234", "f00d")


def test_the_program_is_named_by_its_commit_and_its_files(
    scripts: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = scripts("repeat_campaigns")
    monkeypatch.setattr(script, "PACKAGE", tmp_path)
    (tmp_path / "web_dist").mkdir()
    (tmp_path / "a.py").write_text("1", encoding="utf-8")
    before = script.digest_of_program()
    (tmp_path / "web_dist" / "b.json").write_text("1", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("1", encoding="utf-8")
    assert script.digest_of_program() == before
    (tmp_path / "a.py").write_text("2", encoding="utf-8")
    assert script.digest_of_program() != before
    assert script.commit() == "unknown"  # no repository there


def test_the_report_shows_the_middle_and_the_range(scripts: Any) -> None:
    state = scripts("repeat_state")
    results = [
        {"passed": True, "review_score": 0.9, "llm_calls": 18, "tokens": 30_000, "checks": []},
        {"passed": True, "review_score": 0.7, "llm_calls": 21, "tokens": 26_000, "checks": []},
        {
            "passed": False,
            "review_score": None,
            "llm_calls": 9,
            "tokens": 12_000,
            "error": "a | b",
            "checks": [
                {"name": "completed", "passed": False, "critical": True},
                {"name": "ads.step", "passed": False, "critical": False},
            ],
        },
        {
            "passed": False,
            "completed": False,
            "review_score": None,
            "llm_calls": 7,
            "tokens": 1_486,
            "error": "copy failed",
            "checks": [{"name": "completed", "passed": False, "critical": True}],
        },
    ]
    common = {"id": "a", "category": "normal", "status": "x", "completed": True, "duration_s": 60}
    series = state.Series(
        started=NOON,
        setup={"provider": "gemini", "workflow": "full-campaign@1"},
        briefs=["a"],
        repetitions=5,
        campaigns=[
            {
                "brief": "a",
                "repetition": number,
                "run_id": f"run-{number}",
                "finished": NOON,
                "in_one_go": number != 3,
                "requests": 20,
                "result": {**common, **result},
            }
            for number, result in enumerate(results, 1)
        ],
    )
    text = state.report([state.State(series=[series])], NOON)
    assert "- Campaigns: 4, of which 2 passed and 2 failed." in text
    assert "- Missing: `a` 5." in text
    assert "| Review score of the critic, 0 to 1 | 2 | 0.80 | 0.70 - 0.90 |" in text
    # Not the one that went on later, and not the one that ended at a failed step.
    assert "| Calls | 2 | 19.5 | 18 - 21 |" in text
    assert "| Requests, with the repeated ones | 2 | 20 | 20 |" in text
    assert "| Tokens | 2 | 28,000 | 26,000 - 30,000 |" in text
    assert "| Time in seconds | 2 | 60 | 60 |" in text
    assert "1 of the campaigns did not run to the end: `a` 4." in text
    assert "1 of the campaigns stopped and went on in a later start." in text
    assert "| `ads.step` | no | 1 of 4 |" in text
    assert "| continued | a / b |" in text
    assert "There are no results yet." in state.report([], NOON)


def test_the_report_is_written_again_without_a_request(start: Start, tmp_path: Path) -> None:
    start()
    (tmp_path / "report.md").unlink()
    code, said = start("--report", live=False)
    assert code == 0 and "**Simulated.** No model answered" in said
    assert (tmp_path / "report.md").read_text("utf-8").strip() == said.strip()


def test_a_damaged_state_is_left_alone(start: Start, tmp_path: Path) -> None:
    (tmp_path / "fake.json").write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot be read, and it was left as it is"):
        start()
    assert (tmp_path / "fake.json").read_text(encoding="utf-8") == "{"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--provider", "cloudflare"], "name one with --model"),
        (["--provider", "openai"], "invalid choice"),
        (["--max-calls", "0"], "is not a number from 1"),
        (["--live", "--report"], "not allowed with"),
    ],
)
def test_wrong_options_are_refused(
    script: Any, capsys: pytest.CaptureFixture[str], options: list[str], message: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(options)
    assert message in capsys.readouterr().err


def test_an_unknown_brief_or_workflow_is_named(start: Start) -> None:
    with pytest.raises(SystemExit, match="No such brief: nothing. There are baseline-ecommerce"):
        start("--only", "nothing")
    with pytest.raises(SystemExit, match="no-such-workflow"):
        start("--workflow", "no-such-workflow")


@pytest.mark.parametrize(
    ("provider", "hint", "again"),
    [
        ("gemini", 34, datetime(2027, 3, 2, 8, tzinfo=timezone.utc)),
        ("cloudflare", None, datetime(2027, 3, 2, 0, tzinfo=timezone.utc)),
        ("groq", 420, datetime(2027, 3, 2, 12, tzinfo=timezone.utc)),
        ("cloudflare", 3 * 86_400, datetime(2027, 3, 4, 12, tzinfo=timezone.utc)),
    ],
)
def test_when_the_quota_of_a_day_is_there_again(
    script: Any, provider: str, hint: float | None, again: datetime
) -> None:
    allowance = script.ALLOWANCES[provider]
    assert script.free_again(allowance, NOON, hint) == again


def test_the_day_of_gemini_begins_in_california(script: Any) -> None:
    gemini = script.ALLOWANCES["gemini"]
    early = NOON.replace(hour=7, minute=59)
    assert script.day_of(gemini, early) == "2027-02-28"
    assert script.next_day(gemini, early) == NOON.replace(hour=8)
    assert script.day_of(gemini, NOON.replace(hour=8)) == "2027-03-01"


def test_only_the_chosen_provider_and_its_key_count(script: Any) -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="groq",
        model="qwen/qwen3.8-27b",
        groq_api_key="g" * 24,
        cloudflare_api_token="c" * 24,
        cloudflare_account_id="account",
        fallback_providers="groq",
        agent_overrides={"critic": {"provider": "openai"}},
        free_only=False,
    )
    chosen = script.settings_for(settings, "cloudflare", "@cf/some/model")
    assert (chosen.provider, chosen.model) == ("cloudflare", "@cf/some/model")
    assert chosen.secret("cloudflare_api_token") == "c" * 24
    assert chosen.secret("groq_api_key") is None
    assert (chosen.fallback_providers, chosen.agent_overrides) == ("", {})
    assert chosen.free_only


def test_a_live_start_asks_the_address_of_the_account(
    script: Any, scripts: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every request goes to the provider that was chosen, with its model, and is counted."""
    asked = []

    def answer(request: Any) -> Any:
        asked.append((str(request.url), json.loads(request.content)["model"]))
        return httpx.Response(429, json={"error": {"message": "Account limited (3036)"}})

    live = scripts("live").live_router
    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(
        script, "live_router", lambda *a, **options: live(*a, **options, transport=transport)
    )
    monkeypatch.setattr(script, "build_toolbox", lambda _: script.ToolBox([]))
    keys = {"cloudflare_api_token": "c" * 24, "cloudflare_account_id": "account"}
    monkeypatch.setattr(script, "Settings", lambda: Settings(_env_file=None, **keys))  # type: ignore[call-arg, arg-type]
    options = ["--provider", "cloudflare", "--model", "@cf/some/model", "--live"]
    assert script.main([*options, "--folder", str(tmp_path)], now=lambda: NOON) == 1
    host = "https://api.cloudflare.com/client/v4/accounts/account/ai/v1/chat/completions"
    assert set(asked) == {(host, "@cf/some/model")}
    state = json.loads((tmp_path / "cloudflare.json").read_text(encoding="utf-8"))
    assert state["calls"] == {"2027-03-01": len(asked)}
    assert state["series"][0]["begun"]["starts"] == 1
    assert "c" * 24 not in (tmp_path / "cloudflare.json").read_text(encoding="utf-8")


def test_a_missing_key_is_named_before_a_campaign_begins(
    script: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "Settings", lambda: Settings(_env_file=None))  # type: ignore[call-arg]
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        script.main(["--live", "--folder", str(tmp_path)], now=lambda: NOON)
    assert not (tmp_path / "gemini.json").exists()


def test_only_one_start_at_a_time_works_in_a_folder(
    script: Any, start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two would overwrite the state of each other."""
    (tmp_path / "start.lock").write_bytes(b"")  # of a start that crashed: nobody holds it
    second: list[Any] = []

    def respond(request: CompletionRequest) -> str:
        if not second:
            second.append("it ran")
            options = ["--provider", "fake", "--folder", str(tmp_path)]
            try:
                script.main([*options, "--live"], now=lambda: NOON)
            except SystemExit as refused:
                second[0] = str(refused)
            # A dry run and the report change no state, so they do not have to wait.
            second.append(script.main(options, now=lambda: NOON))
            second.append(script.main([*options, "--report"], now=lambda: NOON))
        return offline_responder(request)

    monkeypatch.setattr(script, "offline_responder", respond)
    assert start("--only", "minimal-input", "--repetitions", "1")[0] == 0
    refused = (
        f"Another start is working in {tmp_path}. Wait until it has ended, or give this one "
        "a folder of its own with --folder."
    )
    assert second == [refused, 0, 0]
    assert _state(tmp_path)["calls"] == {"2027-03-01": CALLS}
    assert not (tmp_path / "start.lock").exists()


def test_a_start_says_that_research_asks_outside_of_the_limit(
    script: Any, start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dry run: nothing is asked, and no key is needed."""
    words = "The research steps also ask Wikipedia. --max-calls does not count these requests."
    monkeypatch.setattr(script, "Settings", lambda: Settings(_env_file=None))  # type: ignore[call-arg]
    assert words in start("--provider", "gemini", live=False)[1]
    assert "also ask" not in start(live=False)[1]  # the demo searches nowhere


def test_the_saved_series_has_the_numbers_of_the_benchmarks(scripts: Any) -> None:
    """``docs/BENCHMARKS.md`` quotes this report, and the report is what the saved state gives."""
    folder = Path(__file__).parents[1] / "docs/benchmarks"
    name = "2026-12-30-repeat-campaigns-gemini-live"
    state = scripts("repeat_state")
    written = datetime(2026, 12, 30, 22, 7, tzinfo=timezone.utc)
    text = state.report([state.read(folder / f"{name}.json")], written)
    assert text == (folder / f"{name}.md").read_text(encoding="utf-8")
    for row in (
        "- Campaigns: 9, of which 9 passed and 0 failed. The plan is 3 briefs x 3 repetitions.",
        "| Review score of the critic, 0 to 1 | 9 | 1.00 | 0.80 - 1.00 |",
        "| Checks that passed | 9 | 97% | 86% - 100% |",
        "| Calls | 9 | 15 | 14 - 17 |",
        "| Tokens | 9 | 19,641 | 17,759 - 28,220 |",
        "| Time in seconds | 9 | 93.4 | 80.9 - 105 |",
    ):
        assert row in text
