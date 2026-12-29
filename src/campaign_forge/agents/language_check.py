"""Recognises the language of a text by its most common short words. No model is called.

It knows only the languages below, and says nothing when it is not sure. That is enough for
the mistake that matters: a model that is asked for German or Italian and answers in English,
the language of its instructions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..domain.language import base_language
from .fields import fields_for_readers

#: A shorter text, such as a headline, says too little about its language.
MIN_WORDS = 8
#: The least share of a text that the common words of its language make up.
MIN_SHARE = 0.15
#: A text of this many words with a smaller share of common words than this is in another
#: language. Terse English copy, such as posts, still has two to three times as many.
LONG_TEXT = 40
STRAY_SHARE = 0.05

# Without the words that neighbouring languages share: "is" (Dutch), "for" (Danish), "con" and
# "un" (Spanish).
_COMMON: dict[str, re.Pattern[str]] = {
    "en": re.compile(
        r"\b(?:the|and|of|to|with|that|this|these|you|your|are|from|have|has|our|its|will|can|"
        r"not|be|been|what|how|when|which|their|they|who|why|just|every|get|more|than|out|up|"
        r"by|an|makes?|made|keeps?)\b",
        re.IGNORECASE,
    ),
    "it": re.compile(
        r"\b(?:il|gli|di|che|\u00e8|e|non|per|dell[aeo]|dei|degli|nel|nell[ae]|sono|pi\u00f9|"
        r"anche|all[aeo]|agli|dall?a?|ogni|tuo|tuoi|tu[ae]|quest[ao]|quando|cosa|hai|puoi|"
        r"tutt[oi]|senza|sull?a?|ti|ecco|dopo)\b|\b(?:un|dell|all|dall|nell|sull)['\u2019]",
        re.IGNORECASE,
    ),
}


def _shares(text: str) -> tuple[int, dict[str, float]]:
    """The number of words, and the share of the common words of every known language."""
    words = len(re.findall(r"[^\W\d_]+", text))
    return words, {
        name: len(common.findall(text)) / max(words, 1) for name, common in _COMMON.items()
    }


def is_clearly_not(text: str, language: str) -> bool:
    """Whether a long text has next to none of the common words of a known ``language``."""
    words, shares = _shares(text)
    return words >= LONG_TEXT and shares[language] < STRAY_SHARE


def guess_language(text: str) -> str | None:
    """The language of ``text`` if it is clearly one of the known ones."""
    words, shares = _shares(text)
    if words < MIN_WORDS:
        return None
    best = max(shares, key=lambda name: shares[name])
    others = max(share for name, share in shares.items() if name != best)
    return best if shares[best] >= MIN_SHARE and shares[best] >= 2 * others else None


def in_wrong_language(data: Mapping[str, Any], tag: str) -> dict[str, str]:
    """The published fields of a text that are clearly not in the language of ``tag``, each with
    the language found. The key "" stands for the text as a whole, when no single field is
    long enough to tell."""
    fields = [*fields_for_readers(data)]
    found = {path: language for path, text in fields if (language := guess_language(text))}
    wrong = {path: name for path, name in found.items() if name != base_language(tag)}
    whole = guess_language("\n".join(text for _, text in fields))
    if not found and whole is not None and whole != base_language(tag):
        return {"": whole}
    return wrong
