"""Texts that would keep the server busy for minutes: one request held a thread, and with it the
whole program, because a search in a text lets nobody else work."""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from campaign_forge.agents.claims import find_claims
from campaign_forge.agents.repeats import repeats_in
from campaign_forge.agents.schemas.content import SocialPost
from campaign_forge.evaluation.figures import find_figures
from campaign_forge.evaluation.launch import _URL
from campaign_forge.evaluation.placeholders import find_placeholders
from campaign_forge.exceptions import InvalidEditError
from campaign_forge.orchestration.edits import MAX_CHARS
from campaign_forge.services.compare import compare
from campaign_forge.services.files import harmless
from campaign_forge.services.kept import compare_words

from ..test_campaigns import ME, _email, _generate, _new, _platform

#: Characters of each text. Before, none of these took less than five seconds.
SIZE = 40_000


def _filled(piece: str) -> str:
    return (piece * SIZE)[:SIZE]


@pytest.mark.parametrize(
    "look, piece",
    [
        (find_figures, "a"),
        (find_figures, "1."),
        (find_figures, "100 a "),
        (find_figures, "EUR 1 "),
        (find_placeholders, "a"),
        (find_placeholders, "a."),
        (find_placeholders, "-"),
        (lambda text: find_claims(text, "en"), "1.1,"),
        (lambda text: find_claims(text, "it"), "1.1,"),
        (_URL.search, "a-"),
        (harmless, "\n"),
        (harmless, "+1 "),
        (lambda text: compare({"a": f"{text} b"}, {"a": f"b {text}"}), "a "),
        (lambda text: compare_words({"a": f"{text} b"}, {"a": f"b {text}"}), "a "),
    ],
)
def test_no_text_takes_long(look: Callable[[str], object], piece: str) -> None:
    text = f"x {_filled(piece)} y"
    started = time.perf_counter()
    look(text)
    assert time.perf_counter() - started < 2


def test_many_hashtags_do_not_take_long() -> None:
    started = time.perf_counter()
    with pytest.raises(ValueError, match="at most 12"):
        SocialPost.model_validate(
            {
                "platform": "X",
                "day": 1,
                "format": "post",
                "caption": "Lamps",
                "visual_idea": "A lamp",
                "hashtags": [f"tag{number}" for number in range(SIZE)],
            }
        )
    assert time.perf_counter() - started < 2


@pytest.mark.parametrize("items", [["x"] * SIZE, [{}] * SIZE])
def test_repeats_in_many_items_do_not_take_long(items: list[object]) -> None:
    """A text that is checked while a person writes can have more items than its contract."""
    started = time.perf_counter()
    assert repeats_in({"bullets": items}, ["Terms apply."]) == []
    assert time.perf_counter() - started < 2


def test_a_text_that_repeats_itself_is_still_compared() -> None:
    """Only the words between the first and the last difference count as rewritten."""
    old = " ".join(["again", "and"] * 2_000)
    new = old.replace("again and", "again or", 1)
    difference = compare({"a": old, "b": "x"}, {"a": new, "b": "x"})
    (change,) = difference.changes
    assert difference.same == 1
    assert [(part.op, part.text) for part in change.segments][:3] == [
        ("same", "again "),
        ("removed", "and "),
        ("added", "or "),
    ]
    assert len(change.segments) == 4
    kept = compare_words({"a": old}, {"a": new})
    assert (kept.words, kept.kept, kept.added) == (4_000, 3_999, 1)
    for text in ({"a": f"{old} or"}, {"a": f"or {old}"}):
        kept = compare_words({"a": old}, text)
        assert (kept.kept, kept.added, kept.removed) == (4_000, 1, ())


def test_a_text_that_is_much_too_long_is_not_looked_at(tmp_path: Path) -> None:
    platform = _platform(tmp_path)
    campaign_id = _new(platform)
    email = _email(_generate(platform, campaign_id))
    long = copy.deepcopy(email.version.artifact.data)
    long["emails"][0]["body"] = "guaranteed " * (MAX_CHARS // 11 + 1)
    many = {**long, "emails": [{}] * (MAX_CHARS + 1)}
    for data in (long, many):
        checked = platform.campaigns.check(ME, campaign_id, email.item.id, data)
        assert (checked.notes, checked.key_messages) == ((), ())
        (problem,) = checked.problems
        assert "longer than 200,000 characters" in problem.message
        with pytest.raises(InvalidEditError, match="longer than 200,000 characters"):
            platform.campaigns.edit(ME, campaign_id, email.item.id, base=1, data=data)
    # Up to that size everything is said, also about a field that is too long.
    long["emails"][0]["body"] = "guaranteed results " * 500
    checked = platform.campaigns.check(ME, campaign_id, email.item.id, long)
    assert checked.notes and [p.path for p in checked.problems] == ["emails.0.body"]
    platform.close()
