"""``evals/compare_critics.py``: the same drafts for both critics, without a real call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.schemas import MODELS_BY_KIND
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.evaluation.checks import check_artifact, critical_failures
from campaign_forge.orchestration import default_registry
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter


def _settings(**values: Any) -> Settings:
    keys = {"groq_api_key": "k" * 24, "gemini_api_key": "k" * 24}
    return Settings(_env_file=None, **{**keys, **values})  # type: ignore[call-arg]


def test_the_drafts_pass_the_checks_by_code(scripts: Any) -> None:
    """Otherwise code would send them back, and the comparison would say nothing about a judge."""
    brief, drafts = scripts("compare_critics").load()
    registry = default_registry()
    assert [d.id for d in drafts if not d.defect] == ["copy-good", "ads-good", "emails-good"]
    assert len({d.id for d in drafts}) == 9
    for draft in drafts:
        kind = registry.spec(draft.writer).output_kind
        value = MODELS_BY_KIND[kind].model_validate(draft.data)
        text = Artifact.from_model(kind, value, produced_by=ProducedBy(agent_id="test"))
        # The claim rules note the invented rating. A note sends nothing back.
        assert critical_failures(check_artifact(text, brief)) == []


def _judge(request: CompletionRequest) -> str:
    """A judge that sees the invented rating with questions, and never with scores."""
    text = request.messages[-1].content
    if "Questions:\n" not in text:
        return json.dumps({"scores": dict.fromkeys(("on_brief", "clarity"), 5)})
    no = "4.8 out of 5" in text
    answers = [{"question": n, "answer": "yes"} for n in range(2, 7)]
    first = {"question": 1, "quote": "4.8 out of 5" if no else "", "answer": "no" if no else "yes"}
    return json.dumps({"answers": [first, *answers]})


def test_the_comparison_counts_found_defects(scripts: Any) -> None:
    script = scripts("compare_critics")
    brief, drafts = script.load()
    some = [d for d in drafts if d.id in ("copy-good", "copy-invented-rating")]
    fake = FakeProvider(_judge, name="groq")
    router = ProviderRouter(_settings(provider="groq"), providers={"groq": fake})
    verdicts, problems = script.compare(brief, some, router)
    assert len(verdicts) == 8 and problems == []
    # As in a real run, another model judges than the one that writes such a text.
    assert {v.model for v in verdicts} == {"openai/gpt-oss-120b"}
    questions = script.summary(some, verdicts).split("\nchecklist\n")[1]
    assert "defects named:          2 of 2" in questions
    assert "good drafts sent back:  0 of 2" in questions
    assert "same decision twice:    2 of 2" in questions


def test_the_comparison_reports_failures_and_stops_at_the_limit(scripts: Any) -> None:
    script, live = scripts("compare_critics"), scripts("live")
    brief, drafts = script.load()
    calls = iter(["not json", "not json"])

    def respond(request: CompletionRequest) -> str:
        if (answer := next(calls, None)) is None:
            raise live.RequestLimitReached("40 requests are used")
        return answer

    router = ProviderRouter(_settings(), providers={"groq": FakeProvider(respond, name="groq")})
    verdicts, problems = script.compare(brief, drafts, router)
    assert verdicts == [] and len(problems) == 2
    assert problems[0].startswith("checklist on copy-good, round 1")
    assert problems[1] == "stopped in round 1: 40 requests are used"
    assert "0 of 0" in script.summary(drafts, verdicts)


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("compare_critics").main([]) == 0
    out = capsys.readouterr().out
    assert "36 calls at gemini" in out and "Nothing was sent" in out


def test_a_live_run_prints_the_comparison_and_writes_the_report(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = scripts("compare_critics")
    fake = FakeProvider(_judge, name="gemini")
    router = ProviderRouter(_settings(provider="gemini"), providers={"gemini": fake})
    monkeypatch.setattr(script, "live_router", lambda settings, provider, gate: router)
    report = tmp_path / "critics.json"
    assert script.main(["--live", "--report", str(report)]) == 0
    assert "judged by gemini-3.1-flash-lite" in capsys.readouterr().out
    assert len(json.loads(report.read_text(encoding="utf-8"))) == len(fake.requests) == 36
