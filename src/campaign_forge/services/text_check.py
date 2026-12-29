"""What code can say about a text and the optional fields of its brief (ADR-058).

Which word rules read it, whether it uses words that the brief excludes, whether it is in the
right language, and where its key messages stand word for word. Code finds words and not
meanings, so every answer says what was looked for.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..agents.claims import DEFAULT_LANGUAGE, checked_as, rule_state, why_unchecked
from ..agents.fields import content_fields, content_text, fields_for_readers
from ..agents.language_check import in_wrong_language, is_clearly_not
from ..agents.schemas import CONTENT_KINDS
from ..domain.artifacts import Artifact
from ..domain.campaign import BriefDraft
from ..domain.language import LANGUAGES, language_name
from ..domain.notes import RuleState, TextNote
from ..domain.wording import find_phrase

#: How much of a field a note about the whole field quotes.
_QUOTE_WORDS = 8


@dataclass(frozen=True)
class WordRules:
    """The word rules for the claims of one text."""

    language: str
    name: str
    state: RuleState
    #: What a reader has to know when the notes are not the whole answer; "" otherwise.
    message: str


@dataclass(frozen=True)
class KeyMessage:
    """A key message of the brief and the fields that have it word for word."""

    text: str
    places: tuple[str, ...]


@dataclass(frozen=True)
class Language:
    """A language that a brief can name."""

    tag: str
    name: str
    word_rules: RuleState


def languages() -> list[Language]:
    """Every language with a name of its own, by name."""
    return [
        Language(tag, name, rule_state(tag))
        for tag, name in sorted(LANGUAGES.items(), key=lambda item: item[1])
    ]


def word_rules(artifact: Artifact) -> WordRules:
    """Which rules read the claims of this text."""
    text = content_text(artifact.data)
    language = checked_as(text, artifact.language)
    message = ""
    if unchecked := why_unchecked(language):
        message = (
            f"{unchecked} So no claim in this text is noted. Read its claims yourself before "
            "you publish it."
        )
    elif (
        artifact.kind in CONTENT_KINDS
        and artifact.language is None
        and language == DEFAULT_LANGUAGE  # and not one that the text itself shows
        and is_clearly_not(text, DEFAULT_LANGUAGE)
    ):
        message = (
            "The brief names no language, and this text does not look like English. Only the "
            "English word rules read it, so claims can be missing from these notes."
        )
    return WordRules(language, language_name(language), rule_state(language), message)


def brief_notes(
    data: Mapping[str, Any], language: str | None, brief: BriefDraft
) -> Iterator[TextNote]:
    """Words that the brief excludes, and fields in another language than ``language``."""
    fields = dict(content_fields(data))
    for path, text in fields.items():
        for words in brief.exclusions:
            if found := find_phrase(text, words):
                yield TextNote("exclusion", path, found, "Your brief says not to say this.")
    if language is None:
        return
    for path, other in in_wrong_language(data, language).items():
        place = path or next(iter(fields))
        yield TextNote(
            "language",
            place,
            first_words(fields[place]),
            f"This looks like {language_name(other)}. The brief asked for "
            f"{language_name(language)}.",
        )


def first_words(text: str) -> str:
    """The start of a field, for a note about all of it."""
    return " ".join(text.split(" ")[:_QUOTE_WORDS])


def key_messages(data: Mapping[str, Any], brief: BriefDraft) -> tuple[KeyMessage, ...]:
    """Where each key message stands word for word. A paraphrase is not found."""
    fields = list(fields_for_readers(data))
    return tuple(
        KeyMessage(words, tuple(path for path, text in fields if find_phrase(text, words)))
        for words in brief.key_messages
    )
