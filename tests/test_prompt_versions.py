"""A changed prompt has a new ``prompt_version`` (see ``tests/prompt_digests.py``)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from campaign_forge import agents
from campaign_forge.agents.library import MarketResearchAgent, common, critic, evidence
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.models import CampaignBrief
from campaign_forge.security import untrusted

from . import prompt_digests
from .prompt_digests import FOLDER, NO_VERSION, OTHERS, SAMPLES, Prompt, prompts, update

SRC = Path(agents.__file__).resolve().parents[2]
#: Every file that writes a prompt. The agents of the registry are found by themselves.
WRITERS = {
    "campaign_forge/agents/assistant.py",
    "campaign_forge/agents/legacy.py",
    "campaign_forge/core/context.py",  # the note after an answer that was cut off
    "campaign_forge/llm.py",  # passes on the prompts of the 1.x agents
    "campaign_forge/orchestration/planner.py",
    "campaign_forge/providers/base.py",
    "campaign_forge/providers/structured.py",  # the question after a wrong answer
}


# --------------------------------------------------------------------------- #
# The prompts of the project
# --------------------------------------------------------------------------- #
def test_every_changed_prompt_has_a_new_version() -> None:
    problems = [
        found
        for name, prompt in prompts().items()
        if (found := prompt_digests.problem(name, prompt, prompt_digests.read(FOLDER, name)))
    ]
    problems += [
        f"{path.stem}: this prompt is gone. Run: python -m tests.prompt_digests"
        for path in FOLDER.glob("*.json")
        if path.stem not in prompts()
    ]
    assert not problems, "\n" + "\n".join(problems)


def test_every_prompt_is_rendered() -> None:
    assert [name for name, prompt in prompts().items() if not prompt.texts] == []


def test_every_place_that_writes_a_prompt_is_known() -> None:
    """A prompt outside of the registry needs a line in ``OTHERS`` of ``prompt_digests.py``."""
    found = {
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if re.search(r"\.from_prompts\(|ChatMessage\(", path.read_text(encoding="utf-8"))
    }
    assert {p for p in found if not p.startswith("campaign_forge/agents/library/")} == WRITERS


@pytest.mark.parametrize(
    "kind, model", [("input.brief@1", CampaignBrief), ("brand.profile@1", BrandProfile)]
)
def test_the_samples_fill_every_field(kind: str, model: type[CampaignBrief]) -> None:
    """An empty field may leave a part of a prompt out, and nobody would see it change."""
    empty = {name for name in model.model_fields if not SAMPLES["artifacts"][kind].get(name)}
    assert empty == set(), f"give them a value for {kind} in tests/data/prompt_samples.json"


# --------------------------------------------------------------------------- #
# Shared fragments
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "module, fragment, agent",
    [
        (common, "JSON_ONLY", "marketing_strategist"),
        (critic, "CUT_NOTICE", "critic"),
        (evidence, "EVIDENCE_RULES", "market_research"),
        (evidence, "SOURCE_RULES", "market_research"),
        (evidence, "ASSUMPTIONS_RULES", "market_research"),
        (untrusted, "UNTRUSTED_DATA_POLICY", "copywriter"),
    ],
)
def test_a_change_in_a_shared_fragment_is_seen(
    monkeypatch: pytest.MonkeyPatch, module: object, fragment: str, agent: str
) -> None:
    before = prompts()[agent].as_file()
    monkeypatch.setattr(module, fragment, getattr(module, fragment) + " Changed.")
    prompts.cache_clear()
    try:
        assert prompts()[agent].as_file() != before
    finally:
        prompts.cache_clear()


@pytest.mark.parametrize("function", ["feedback_section", "brand_rule"])
def test_a_change_in_a_shared_function_is_seen(
    monkeypatch: pytest.MonkeyPatch, function: str
) -> None:
    before = prompts()["social_media"].as_file()
    original = getattr(common, function)
    monkeypatch.setattr(common, function, lambda inputs: f"{original(inputs)} Changed.")
    prompts.cache_clear()
    try:
        assert prompts()["social_media"].as_file() != before
    finally:
        prompts.cache_clear()


def test_a_change_of_the_declared_fields_is_seen(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine leaves the other fields of the brief out, so they are not in the prompt."""
    agent = MarketResearchAgent
    before = prompts()[agent.spec.id].as_file()
    inputs = tuple(common.BRIEF if i.name == "brief" else i for i in agent.spec.inputs)
    monkeypatch.setattr(agent, "spec", agent.spec.model_copy(update={"inputs": inputs}))
    prompts.cache_clear()
    try:
        assert prompts()[agent.spec.id].as_file() != before
    finally:
        prompts.cache_clear()


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #
def _prompt(text: str, version: str = "1") -> Prompt:
    return Prompt(version=version, source="src/an_agent.py", texts={"plain": text})


def test_the_command_refuses_a_change_without_a_new_version(tmp_path: Path) -> None:
    assert update({"a": _prompt("one")}, tmp_path) == []
    [refused] = update({"a": _prompt("two")}, tmp_path)
    assert "a: the prompt changed, but its prompt_version is still '1'" in refused
    assert "src/an_agent.py" in refused and "python -m tests.prompt_digests" in refused
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == _prompt("one").as_file()

    assert update({"a": _prompt("two", "2")}, tmp_path) == []
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == _prompt("two", "2").as_file()


def test_the_command_accepts_a_version_that_was_not_released_yet(tmp_path: Path) -> None:
    update({"a": _prompt("one", "2")}, tmp_path)
    assert update({"a": _prompt("both changes", "2")}, tmp_path, unreleased=True) == []
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == (
        _prompt("both changes", "2").as_file()
    )


def test_the_command_settles_a_merge_conflict_and_removes_what_is_gone(tmp_path: Path) -> None:
    ours, theirs = _prompt("ours", "2").as_file(), _prompt("theirs", "2").as_file()
    conflict = f"<<<<<<< HEAD\n{ours}=======\n{theirs}>>>>>>> branch\n"
    (tmp_path / "a.json").write_text(conflict, encoding="utf-8")
    (tmp_path / "gone.json").write_text(ours, encoding="utf-8")
    assert "no digests are stored" in prompt_digests.problem("a", _prompt("both", "2"), conflict)
    assert update({"a": _prompt("both", "2")}, tmp_path) == []
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]


def test_a_prompt_without_a_version_only_has_to_be_written_again(tmp_path: Path) -> None:
    update({"a": _prompt("one", NO_VERSION)}, tmp_path)
    changed = _prompt("two", NO_VERSION)
    stored = (tmp_path / "a.json").read_text(encoding="utf-8")
    assert prompt_digests.problem("a", changed, stored).startswith("a: the prompt or its version")
    assert update({"a": changed}, tmp_path) == []


def test_the_command_writes_the_files_and_shows_a_prompt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(prompt_digests, "FOLDER", tmp_path / "prompts")
    assert prompt_digests.main([]) == 0
    written = {p.stem for p in (tmp_path / "prompts").iterdir()}
    assert written == set(prompts()) and set(OTHERS) <= written
    (tmp_path / "prompts" / "ad_copy.json").write_text(
        json.dumps({"version": prompts()["ad_copy"].version, "digests": {}}), encoding="utf-8"
    )
    assert prompt_digests.main([]) == 1
    assert "ad_copy: the prompt changed" in capsys.readouterr().err
    assert prompt_digests.main(["--show", "ad_copy"]) == 0
    assert "===== ad_copy: revision" in capsys.readouterr().out
