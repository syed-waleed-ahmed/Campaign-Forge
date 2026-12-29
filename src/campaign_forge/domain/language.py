"""The languages a campaign can be written in.

A brief holds a language tag such as ``it`` or ``pt-BR``, never free text: a tag has one
meaning for a model, for the word rules and for a browser, and it cannot carry an
instruction. Any region can follow a language of the list, so ``es-AR`` works although only
the common variants have a name of their own.
"""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import BeforeValidator

#: Tag and English name of every language, with the variants people ask for by name.
LANGUAGES: dict[str, str] = {
    "sq": "Albanian",
    "ar": "Arabic",
    "eu": "Basque",
    "bn": "Bengali",
    "bg": "Bulgarian",
    "ca": "Catalan",
    "zh": "Chinese",
    "zh-Hans": "Chinese (simplified)",
    "zh-Hant": "Chinese (traditional)",
    "hr": "Croatian",
    "cs": "Czech",
    "da": "Danish",
    "nl": "Dutch",
    "nl-BE": "Dutch (Belgium)",
    "en": "English",
    "en-GB": "English (United Kingdom)",
    "en-US": "English (United States)",
    "et": "Estonian",
    "fil": "Filipino",
    "fi": "Finnish",
    "fr": "French",
    "fr-CA": "French (Canada)",
    "gl": "Galician",
    "de": "German",
    "de-AT": "German (Austria)",
    "de-CH": "German (Switzerland)",
    "el": "Greek",
    "he": "Hebrew",
    "hi": "Hindi",
    "hu": "Hungarian",
    "is": "Icelandic",
    "id": "Indonesian",
    "ga": "Irish",
    "it": "Italian",
    "it-CH": "Italian (Switzerland)",
    "ja": "Japanese",
    "ko": "Korean",
    "lv": "Latvian",
    "lt": "Lithuanian",
    "mk": "Macedonian",
    "ms": "Malay",
    "mt": "Maltese",
    "nb": "Norwegian (Bokmal)",
    "fa": "Persian",
    "pl": "Polish",
    "pt": "Portuguese",
    "pt-BR": "Portuguese (Brazil)",
    "pt-PT": "Portuguese (Portugal)",
    "pa": "Punjabi",
    "ro": "Romanian",
    "ru": "Russian",
    "sr": "Serbian",
    "sk": "Slovak",
    "sl": "Slovenian",
    "es": "Spanish",
    "es-419": "Spanish (Latin America)",
    "es-ES": "Spanish (Spain)",
    "sw": "Swahili",
    "sv": "Swedish",
    "ta": "Tamil",
    "th": "Thai",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
}

_TAG_RE = re.compile(r"([a-z]{2,3})(?:-([a-z]{4}))?(?:-([a-z]{2}|[0-9]{3}))?", re.IGNORECASE)


def base_language(tag: str) -> str:
    """The language of a tag without its script and region: ``it`` for ``it-CH``."""
    return tag.split("-", 1)[0]


def language_name(tag: str) -> str:
    """The English name of a tag, such as ``Italian`` or ``Spanish (AR)``."""
    if tag in LANGUAGES:
        return LANGUAGES[tag]
    language, _, variant = tag.partition("-")
    # Stored data can name a language that a later list no longer has.
    name = LANGUAGES.get(language, language)
    return f"{name} ({variant})" if variant else name


def normalise_tag(value: object) -> object:
    """A tag in its usual form (``pt-BR``); an empty text means that none is set.

    Raises:
        ValueError: if it is not a tag, or its language is not in :data:`LANGUAGES`.
    """
    if value is None or not isinstance(value, str):
        return value
    text = value.strip().replace("_", "-")
    if not text:
        return None
    match = _TAG_RE.fullmatch(text)
    if match is None or match[1].lower() not in LANGUAGES:
        raise ValueError(
            f"{text[:40]!r} is not a language the app knows. Use a language tag such as "
            "'it', 'de-AT' or 'pt-BR'."
        )
    language, script, region = match.groups()
    parts = [language.lower(), *([script.title()] if script else [])]
    return "-".join([*parts, *([region.upper()] if region else [])])


#: A tag whose language is in :data:`LANGUAGES`, in its usual form, or ``None``.
LanguageTag = Annotated[str | None, BeforeValidator(normalise_tag)]
