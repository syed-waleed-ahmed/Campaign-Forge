"""End-to-end tests for the CLI (workflow patched with a FakeLLM-backed one)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge import cli
from campaign_forge.config import Settings
from campaign_forge.models import CampaignResult
from campaign_forge.workflow import CampaignWorkflow

from .conftest import FakeLLM

_VALID_BRIEF = {
    "product_name": "EcoSip",
    "product_description": "Insulated bottle.",
    "target_audience": "professionals",
    "goal": "sales",
    "tone": "fun",
    "channels": ["email", "instagram"],
}


class _FakeWorkflow(CampaignWorkflow):
    """Real orchestration logic, but backed by the deterministic FakeLLM."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings, llm=FakeLLM())  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _patch_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "CampaignWorkflow", _FakeWorkflow)


def test_run_json_output_and_save(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "run",
            "--product-name",
            "EcoSip",
            "--description",
            "Insulated bottle.",
            "--audience",
            "professionals",
            "--goal",
            "sales",
            "--tone",
            "fun",
            "--channels",
            "email,instagram",
            "--output-dir",
            str(tmp_path),
            "--json",
        ]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["marketing_copy"]["tagline"] == "Sip Smart, Live Green"
    assert data["saved_path"]
    assert Path(data["saved_path"]).exists()


def test_run_defaults_to_run_subcommand(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "--product-name",
            "P",
            "--description",
            "D",
            "--audience",
            "A",
            "--goal",
            "G",
            "--tone",
            "T",
            "--channels",
            "email",
            "--no-save",
            "--json",
        ]
    )
    assert code == 0
    assert json.loads(capsys.readouterr().out)["saved_path"] is None


def test_run_missing_fields_non_interactive_returns_2() -> None:
    # Under pytest stdin is not a TTY, so missing fields cannot be prompted for.
    assert cli.main(["run", "--json"]) == 2


def test_batch_json_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    briefs_file = tmp_path / "briefs.json"
    briefs_file.write_text(json.dumps([_VALID_BRIEF, _VALID_BRIEF]), encoding="utf-8")

    code = cli.main(
        ["batch", str(briefs_file), "--output-dir", str(tmp_path), "--workers", "2", "--json"]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data) == 2
    assert all(item["ok"] for item in data)
    assert all(Path(item["saved_path"]).exists() for item in data)


def test_batch_partial_failure_returns_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _FailingWorkflow(CampaignWorkflow):
        def __init__(self, settings: Settings) -> None:
            super().__init__(settings, llm=FakeLLM(fail_on="Broken"))  # type: ignore[arg-type]

    monkeypatch.setattr(cli, "CampaignWorkflow", _FailingWorkflow)
    good = dict(_VALID_BRIEF)
    broken = {**_VALID_BRIEF, "product_name": "Broken"}
    briefs_file = tmp_path / "briefs.json"
    briefs_file.write_text(json.dumps([good, broken]), encoding="utf-8")

    code = cli.main(["batch", str(briefs_file), "--output-dir", str(tmp_path), "--json"])
    assert code == 1
    data = json.loads(capsys.readouterr().out)
    statuses = {item["product_name"]: item["ok"] for item in data}
    assert statuses["EcoSip"] is True
    assert statuses["Broken"] is False


def test_run_human_readable_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "run",
            "--product-name",
            "EcoSip",
            "--description",
            "Insulated bottle.",
            "--audience",
            "professionals",
            "--goal",
            "sales",
            "--tone",
            "fun",
            "--channels",
            "email",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Campaign Brief" in out
    assert "Image prompts" in out
    assert "Saved" in out


def test_batch_human_readable_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    briefs_file = tmp_path / "briefs.json"
    briefs_file.write_text(json.dumps([_VALID_BRIEF, _VALID_BRIEF]), encoding="utf-8")
    code = cli.main(["batch", str(briefs_file), "--output-dir", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "Batch summary" in out
    assert "ok" in out


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--version"])
    assert excinfo.value.code == 0
    assert "campaign-forge" in capsys.readouterr().out


@pytest.mark.parametrize("workers", ["-1", "0", "500", "lots"])
def test_invalid_worker_counts_exit_cleanly_with_code_2(
    workers: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["batch", "briefs.json", "--workers", workers])
    assert excinfo.value.code == 2
    assert "--workers" in capsys.readouterr().err


def test_batch_saves_each_result_as_it_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    briefs = [{**_VALID_BRIEF, "product_name": name} for name in ("Alpha", "Broken Disk", "Gamma")]
    path = tmp_path / "briefs.json"
    path.write_text(json.dumps(briefs), encoding="utf-8")
    saved_before_batch_returned: list[str] = []
    real_save = CampaignResult.save

    def save(self: CampaignResult, output_dir: Path | str) -> Path:
        if self.brief.product_name == "Broken Disk":
            raise OSError("disk full")
        saved_before_batch_returned.append(self.brief.product_name)
        return real_save(self, output_dir)

    class _CheckedWorkflow(_FakeWorkflow):
        def run_batch(self, *args: Any, **kwargs: Any) -> Any:
            saved_before_batch_returned.clear()
            results = super().run_batch(*args, **kwargs)
            # Saving happened inside on_result, i.e. before run_batch returned.
            assert sorted(saved_before_batch_returned) == ["Alpha", "Gamma"]
            return results

    monkeypatch.setattr(CampaignResult, "save", save)
    monkeypatch.setattr(cli, "CampaignWorkflow", _CheckedWorkflow)
    code = cli.main(["batch", str(path), "--output-dir", str(tmp_path / "out"), "--json"])
    assert code == 1  # a result that could not be saved is a failure
    payload = json.loads(capsys.readouterr().out)
    by_name = {item["product_name"]: item for item in payload}
    assert by_name["Broken Disk"]["error"] == "could not save: disk full"
    assert by_name["Alpha"]["saved_path"] and by_name["Gamma"]["saved_path"]

    code = cli.main(["batch", str(path), "--output-dir", str(tmp_path / "out2")])
    assert code == 1
    assert "could not save: disk full" in capsys.readouterr().out
