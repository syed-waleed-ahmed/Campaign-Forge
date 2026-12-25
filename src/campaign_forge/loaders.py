"""Helpers for reading text files, and campaign briefs, from disk."""

from __future__ import annotations

import codecs
import json
from pathlib import Path

from pydantic import ValidationError

from .exceptions import ConfigurationError
from .models import CampaignBrief


def decode_text(data: bytes, errors: str = "replace") -> str:
    """Text as editors and Excel save it: UTF-8 (with or without a mark), UTF-16 or Windows.

    ``errors`` is for bytes that fit none of them, as in :meth:`bytes.decode`.
    """
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors=errors)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors=errors)


def json_text(data: bytes, name: str) -> str:
    """The text of the JSON file ``name``, in the encodings of :func:`decode_text`.

    Notes stay readable with one letter replaced. In JSON that letter can be part of a
    name or a banned term, and the changed value would still be valid.

    Raises:
        ConfigurationError: if a byte cannot be decoded.
    """
    try:
        return decode_text(data, errors="strict")
    except UnicodeDecodeError as exc:
        raise ConfigurationError(f"{name} cannot be read as text; save it as UTF-8: {exc}") from exc


def load_briefs(path: Path) -> list[CampaignBrief]:
    """Load and validate one or more campaign briefs from a JSON file.

    The file may contain either a single brief object or an array of them.

    Raises:
        ConfigurationError: if the file is missing, not readable as text, not valid
            JSON, or contains a brief that fails validation.
    """
    try:
        raw = json_text(path.read_bytes(), str(path))
    except OSError as exc:
        raise ConfigurationError(f"Could not read briefs file {path}: {exc}") from exc

    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:  # also nested too deeply, or a huge number
        raise ConfigurationError(f"{path} is not valid JSON: {exc}") from exc

    items = data if isinstance(data, list) else [data]
    if not items:
        raise ConfigurationError(f"{path} contains no briefs.")

    briefs: list[CampaignBrief] = []
    for index, item in enumerate(items):
        try:
            briefs.append(CampaignBrief.model_validate(item))
        except ValidationError as exc:
            raise ConfigurationError(f"Invalid brief at index {index} in {path}:\n{exc}") from exc
    return briefs
