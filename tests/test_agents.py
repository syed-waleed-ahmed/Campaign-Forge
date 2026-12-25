"""Tests for the individual agents (using the FakeLLM)."""

from __future__ import annotations

import json

import pytest

from campaign_forge.agents import (
    ArtDirectorAgent,
    BaseAgent,
    CopywriterAgent,
    ManagerAgent,
    ResearchAgent,
)
from campaign_forge.agents.manager import MIN_BRIEF_WORDS, check_brief
from campaign_forge.exceptions import OutputParsingError
from campaign_forge.models import CampaignBrief, CopyContent

from .conftest import COPY_PAYLOAD, MANAGER_TEXT, FakeLLM


class _ScriptedLLM(FakeLLM):
    """Returns scripted answers in order, recording every prompt."""

    def __init__(self, *answers: str) -> None:
        super().__init__()
        self._answers = list(answers)

    def complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
        self.calls.append((system_prompt, user_prompt, json_mode))
        return self._answers.pop(0)


def test_research_agent_returns_text(sample_brief: CampaignBrief, fake_llm: FakeLLM) -> None:
    result = ResearchAgent(fake_llm).run(sample_brief)  # type: ignore[arg-type]
    assert "Audience" in result
    assert fake_llm.calls[0][2] is False  # research does not use json mode


def test_copywriter_returns_validated_copy(sample_brief: CampaignBrief, fake_llm: FakeLLM) -> None:
    copy = CopywriterAgent(fake_llm).run(sample_brief, "research")  # type: ignore[arg-type]
    assert isinstance(copy, CopyContent)
    assert copy.tagline == "Sip Smart, Live Green"
    assert fake_llm.calls[0][2] is True  # copywriter uses json mode


def test_copywriter_raises_on_bad_json(sample_brief: CampaignBrief) -> None:
    class BadLLM(FakeLLM):
        def complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
            return "this is not json"

    with pytest.raises(OutputParsingError) as excinfo:
        CopywriterAgent(BadLLM()).run(sample_brief, "research")  # type: ignore[arg-type]
    assert excinfo.value.agent == "copywriter"


def test_copywriter_raises_on_incomplete_json(sample_brief: CampaignBrief) -> None:
    class PartialLLM(FakeLLM):
        def complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
            return '{"tagline": "only tagline"}'

    with pytest.raises(OutputParsingError):
        CopywriterAgent(PartialLLM()).run(sample_brief, "research")  # type: ignore[arg-type]


def test_copywriter_repairs_after_first_bad_response(sample_brief: CampaignBrief) -> None:
    class FlakyLLM(FakeLLM):
        """Returns garbage once, then valid JSON on the repair attempt."""

        def __init__(self) -> None:
            super().__init__()
            self.attempts = 0

        def complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
            self.attempts += 1
            if self.attempts == 1:
                return "sorry, here is your copy!"  # not JSON
            return json.dumps(COPY_PAYLOAD)

    llm = FlakyLLM()
    copy = CopywriterAgent(llm).run(sample_brief, "research")  # type: ignore[arg-type]
    assert isinstance(copy, CopyContent)
    assert copy.tagline == COPY_PAYLOAD["tagline"]
    assert llm.attempts == 2  # first failed, repair succeeded


def test_art_director_parses_json(
    sample_brief: CampaignBrief, sample_copy: CopyContent, fake_llm: FakeLLM
) -> None:
    prompts = ArtDirectorAgent(fake_llm).run(sample_brief, "research", sample_copy)  # type: ignore[arg-type]
    assert len(prompts) == 2
    assert all(isinstance(p, str) and p for p in prompts)


def test_art_director_falls_back_to_line_parsing(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    class LinesLLM(FakeLLM):
        def complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool = False) -> str:
            return (
                "1. A vivid beach scene with a teal bottle in the sun\n"
                "2. Minimalist studio shot on a clean white background"
            )

    prompts = ArtDirectorAgent(LinesLLM()).run(sample_brief, "research", sample_copy)  # type: ignore[arg-type]
    assert len(prompts) == 2
    assert prompts[0].startswith("A vivid beach")


def test_manager_returns_markdown(
    sample_brief: CampaignBrief, sample_copy: CopyContent, fake_llm: FakeLLM
) -> None:
    brief = ManagerAgent(fake_llm).run(sample_brief, "research", sample_copy, ["p1"])  # type: ignore[arg-type]
    assert brief.startswith("# Campaign Brief")


def test_base_agent_requires_name_and_prompt() -> None:
    with pytest.raises(TypeError, match="must define class attribute"):

        class BrokenAgent(BaseAgent):
            pass


def test_empty_image_prompts_are_repaired_once_then_fail(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    llm = _ScriptedLLM('{"image_prompts": []}', '{"image_prompts": []}')
    with pytest.raises(OutputParsingError, match="no usable image prompts"):
        ArtDirectorAgent(llm).run(sample_brief, "research", sample_copy)  # type: ignore[arg-type]
    assert len(llm.calls) == 2


def test_repair_recovers_image_prompts(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    good = '{"image_prompts": ["A teal bottle on a sunlit beach, vibrant mood"]}'
    llm = _ScriptedLLM("{}", good)
    prompts = ArtDirectorAgent(llm).run(sample_brief, "research", sample_copy)  # type: ignore[arg-type]
    assert prompts == ["A teal bottle on a sunlit beach, vibrant mood"]
    assert "no usable image prompts" in llm.calls[1][1]


def test_check_brief_tells_a_degenerate_brief_from_a_partial_one() -> None:
    assert check_brief("ok").degenerate
    good = check_brief(MANAGER_TEXT)
    assert not good.degenerate and good.missing_sections == ()
    partial = check_brief("# Brief\n\n## Overview\n" + "word " * MIN_BRIEF_WORDS)
    assert not partial.degenerate
    assert "Deliverables" in partial.missing_sections
    assert any("missing" in p for p in partial.problems())


def test_degenerate_brief_is_repaired_once_then_fails(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    llm = _ScriptedLLM("ok", "still ok")
    with pytest.raises(OutputParsingError, match="unusable"):
        ManagerAgent(llm).run(sample_brief, "research", sample_copy, ["p1"])  # type: ignore[arg-type]
    assert "no Markdown section headings" in llm.calls[1][1]


def test_repair_recovers_a_full_brief(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    llm = _ScriptedLLM("ok", MANAGER_TEXT)
    result = ManagerAgent(llm).run(sample_brief, "research", sample_copy, ["p1"])  # type: ignore[arg-type]
    assert result == MANAGER_TEXT


def test_brief_missing_a_section_is_accepted_after_repair(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    partial = "# Brief\n\n## Overview\n" + "word " * MIN_BRIEF_WORDS
    llm = _ScriptedLLM(partial, partial)
    result = ManagerAgent(llm).run(sample_brief, "research", sample_copy, [])  # type: ignore[arg-type]
    assert result == partial
    assert len(llm.calls) == 2
