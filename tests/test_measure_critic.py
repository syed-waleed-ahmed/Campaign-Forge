"""``evals/measure_critic.py``: the critic on drafts with known defects, without a real call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.schemas import MODELS_BY_KIND
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.evaluation.checks import check_artifact
from campaign_forge.orchestration import default_registry
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter


def _settings(**values: Any) -> Settings:
    keys = {"groq_api_key": "k" * 24, "gemini_api_key": "k" * 24}
    return Settings(_env_file=None, **{**keys, **values})  # type: ignore[call-arg]


def test_the_drafts_pass_the_checks_by_code(scripts: Any) -> None:
    """Otherwise code would send them back, and the result would say nothing about the judge.
    The word rules note an invented rating and an invented price reduction, but only as advice."""
    brief, drafts = scripts("measure_critic").load()
    registry = default_registry()
    good = ["copy-good", "ads-good", "emails-good", "copy-no-price"]
    assert [d.id for d in drafts if not d.defect] == good
    assert len({d.id for d in drafts}) == len(drafts) == 10
    noted = []
    for draft in drafts:
        kind = registry.spec(draft.writer).output_kind
        value = MODELS_BY_KIND[kind].model_validate(draft.data)
        text = Artifact.from_model(kind, value, produced_by=ProducedBy(agent_id="test"))
        failed = [check for check in check_artifact(text, brief) if not check.passed]
        noted += [(draft.id, check.name, check.critical) for check in failed]
    assert noted == [
        ("copy-invented-rating", "risky_claims", False),
        ("emails-invented-offer", "risky_claims", False),
    ]


def _judge(request: CompletionRequest) -> str:
    """A judge that sees the invented rating, and nothing else."""
    no = "4.8 out of 5" in request.messages[-1].content
    answers = [{"question": n, "answer": "yes"} for n in range(2, 7)]
    first = {"question": 1, "quote": "4.8 out of 5" if no else "", "answer": "no" if no else "yes"}
    return json.dumps({"answers": [first, *answers]})


def test_the_result_counts_found_defects(scripts: Any) -> None:
    script = scripts("measure_critic")
    brief, drafts = script.load()
    some = script.choose(drafts, ["copy-good", "copy-invented"])
    fake = FakeProvider(_judge, name="groq")
    router = ProviderRouter(_settings(provider="groq"), providers={"groq": fake})
    verdicts, problems = script.measure(brief, some, router)
    assert len(verdicts) == 4 and problems == []
    # As in a real run, another model judges than the one that writes such a text.
    assert {v.model for v in verdicts} == {"openai/gpt-oss-120b"}
    result = script.summary(some, verdicts)
    assert "defects named:          2 of 2" in result
    assert "good drafts sent back:  0 of 2" in result
    assert "same decision twice:    2 of 2" in result


def test_the_critic_gets_the_brief_as_in_a_run(scripts: Any) -> None:
    """The core copy is written without the channels, the ads with them."""
    script = scripts("measure_critic")
    brief, drafts = script.load()
    fake = FakeProvider(_judge, name="groq")
    router = ProviderRouter(_settings(provider="groq"), providers={"groq": fake})
    script.measure(brief, script.choose(drafts, ["copy-good", "ads-good"]), router, rounds=1)
    copy, ads = (request.messages[-1].content for request in fake.requests)
    assert "calm and factual" in copy and "google ads" not in copy
    assert "google ads" in ads


def test_drafts_are_chosen_by_how_their_ids_begin(scripts: Any) -> None:
    script = scripts("measure_critic")
    _, drafts = script.load()
    assert script.choose(drafts, []) == drafts
    assert len(script.choose(drafts, ["copy"])) == 5
    assert [d.id for d in script.choose(drafts, ["ads-good", "ads-s"])] == [
        "ads-good",
        "ads-same-point",
    ]
    with pytest.raises(SystemExit, match="No draft 'blog'"):
        script.choose(drafts, ["copy", "blog"])


def test_the_result_reports_failures_and_stops_at_the_limit(scripts: Any) -> None:
    script, live = scripts("measure_critic"), scripts("live")
    brief, drafts = script.load()
    calls = iter(["not json", "not json"])

    def respond(request: CompletionRequest) -> str:
        if (answer := next(calls, None)) is None:
            raise live.RequestLimitReached("40 requests are used")
        return answer

    router = ProviderRouter(_settings(), providers={"groq": FakeProvider(respond, name="groq")})
    verdicts, problems = script.measure(brief, drafts, router)
    assert verdicts == [] and len(problems) == 2
    assert problems[0].startswith("no review of copy-good in round 1")
    assert problems[1] == "stopped in round 1: 40 requests are used"
    assert "0 of 0" in script.summary(drafts, verdicts)


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_critic").main([]) == 0
    out = capsys.readouterr().out
    assert "20 reviews at gemini" in out and "at most 40 requests" in out
    assert "Nothing was sent" in out
    copy = ["--provider", "groq", "--drafts", "copy-good", "--rounds", "1"]
    assert scripts("measure_critic").main(copy) == 0
    out = capsys.readouterr().out
    assert "1 reviews at groq" in out and "at most 2 requests" in out


def test_a_live_run_prints_the_result_and_writes_the_report(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = scripts("measure_critic")
    fake = FakeProvider(_judge, name="gemini")
    router = ProviderRouter(_settings(provider="gemini"), providers={"gemini": fake})
    monkeypatch.setattr(script, "live_router", lambda settings, provider, gate: router)
    report = tmp_path / "critics.json"
    assert script.main(["--live", "--report", str(report)]) == 0
    assert capsys.readouterr().out.count("gemini-3.1-flash-lite") == 10
    assert len(json.loads(report.read_text(encoding="utf-8"))) == len(fake.requests) == 20
