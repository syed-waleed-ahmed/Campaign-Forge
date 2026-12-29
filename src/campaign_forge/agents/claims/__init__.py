"""Word rules for claims that need proof before they are published, by language (ADR-058).

A rule finds words, not lies: it says what a person has to check, never that something is
allowed or forbidden. A text is checked with the rules of its own language. For a language
without rules the app says so; silence would look like "no problem".
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

from ...domain.language import base_language, language_name
from ...domain.notes import RuleState, SafetyCategory
from ..language_check import guess_language
from . import english, italian

#: The language of a text whose brief names none, unless the text is clearly in another one.
DEFAULT_LANGUAGE = "en"


class Phrase(NamedTuple):
    """Words that a rule found, exactly as they are in the text."""

    start: int
    category: SafetyCategory
    quote: str

    @property
    def end(self) -> int:
        return self.start + len(self.quote)


@dataclass(frozen=True)
class ClaimRules:
    """The rules of one language."""

    patterns: Mapping[SafetyCategory, re.Pattern[str]]
    enabled: bool

    def find(self, text: str) -> list[Phrase]:
        """The phrases in the order of the text. One inside a longer one says nothing new:
        "guaranteed returns" is one finding and not two."""
        found = [
            Phrase(match.start(), category, match.group(0))
            for category, pattern in self.patterns.items()
            for match in pattern.finditer(text)
        ]
        longest_first = sorted(found, key=lambda phrase: (phrase.start, -phrase.end))
        kept: list[Phrase] = []
        for phrase in longest_first:
            if not kept or phrase.end > kept[-1].end:
                kept.append(phrase)
        return kept


CLAIM_RULES: dict[str, ClaimRules] = {
    "en": ClaimRules(english.PATTERNS, enabled=True),
    "it": ClaimRules(italian.PATTERNS, enabled=italian.READ_BY_A_SPEAKER),
}


def checked_as(text: str, language: str | None) -> str:
    """The language whose rules ``text`` gets: the named one, or the one it is clearly in."""
    return language or guess_language(text) or DEFAULT_LANGUAGE


def in_english(text: str, language: str | None) -> bool:
    """Whether ``text`` gets the English rules."""
    return base_language(checked_as(text, language)) == "en"


def rule_state(language: str) -> RuleState:
    """Whether the word rules for this language run."""
    rules = CLAIM_RULES.get(base_language(language))
    if rules is None:
        return "none"
    return "on" if rules.enabled else "off"


def find_claims(text: str, language: str | None = None) -> list[Phrase]:
    """The phrases in ``text`` that need proof. Empty when its language has no rules in use,
    so read :func:`why_unchecked` before you take that for good news."""
    tag = checked_as(text, language)
    return CLAIM_RULES[base_language(tag)].find(text) if rule_state(tag) == "on" else []


def why_unchecked(language: str) -> str:
    """One sentence about a language whose rules do not run; "" when they do."""
    name = language_name(language)
    return {
        "on": "",
        "off": f"The word rules for {name} are written but switched off, because no one who "
        f"speaks {name} well has read them yet.",
        "none": f"There are no word rules for {name}.",
    }[rule_state(language)]
