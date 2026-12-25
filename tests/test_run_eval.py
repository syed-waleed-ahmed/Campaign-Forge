"""The eval harness ``evals/run_eval.py``, offline, and the grounding check it uses."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from campaign_forge.evaluation import grounded

_SCRIPT = Path(__file__).resolve().parents[1] / "evals" / "run_eval.py"


@pytest.fixture(scope="module")
def run_eval() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_eval", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_eval"] = module  # its dataclasses look themselves up there
    spec.loader.exec_module(module)
    return module


def test_the_offline_corpus_passes(
    run_eval: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_eval.main(["--offline", "--min-pass-rate", "1.0"]) == 0
    assert "10/10 passed" in capsys.readouterr().out


def test_a_workflow_is_scored_and_reported(
    run_eval: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.json"
    code = run_eval.main(
        ["--offline", "--workflow", "full-campaign", "--limit", "3", "--report", str(report)]
    )
    assert code == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    # 12 agent calls + 2 research-plan calls per brief (offline search is configured).
    assert data["summary"]["passed"] == 3 and data["summary"]["llm_calls"] == 42
    assert any(c["name"] == "report.report_sections" for c in data["results"][0]["checks"])
    with pytest.raises(Exception, match="Unknown workflow"):
        run_eval.main(["--offline", "--workflow", "nope"])
    capsys.readouterr()


def test_grounding_ignores_generic_words() -> None:
    assert grounded("The Bottle", "the plan is great") is False
    assert grounded("The Bottle", "A plan for the bottle launch") is True
    assert grounded("EcoSip Reusable Bottle", "Introducing ECOSIP to the world") is True
    assert grounded("The New App", "the new app is here") is True  # only generic tokens
    assert grounded("\u7eff\u8336", "\u5173\u4e8e\u7eff\u8336\u7684\u7b80\u62a5") is True
