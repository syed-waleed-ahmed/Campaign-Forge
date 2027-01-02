"""The documentation names every setting with its real default, and its links lead somewhere."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import AliasChoices

from campaign_forge.config import Settings

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    *sorted(ROOT.glob("*.md")),
    *sorted((ROOT / "docs").rglob("*.md")),
    ROOT / "evals" / "README.md",
]

ROW = re.compile(r"^\| `([A-Z][A-Z0-9_]+)` \| (.+?) \| ", re.MULTILINE)
CODE_BLOCK = re.compile(r"^( *)```.*?^\1```", re.MULTILINE | re.DOTALL)
LINK = re.compile(r"\]\(([^()\s]+)\)")
HEADING = re.compile(r"^#{1,6} (.+?)\s*$", re.MULTILINE)


def _variable(name: str) -> str:
    alias = Settings.model_fields[name].validation_alias
    return str(alias.choices[0]) if isinstance(alias, AliasChoices) else f"CF_{name.upper()}"


def _written(value: Any) -> str:
    """The default as the page writes it."""
    if value is None:
        return "unset"
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    if isinstance(value, (list, dict, tuple)):
        return f"`{json.dumps(value)}`" if value else "unset"
    if isinstance(value, Path):
        return f"`{value.as_posix()}`"
    return f"`{value}`" if value != "" else "unset"


def test_configuration_page_lists_every_setting_with_its_default() -> None:
    rows = ROW.findall((ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8"))
    documented = dict(rows)
    assert len(rows) == len(documented), "a setting is listed twice"
    expected = {
        _variable(name): _written(field.get_default(call_default_factory=True))
        for name, field in Settings.model_fields.items()
    }
    assert {name: documented.get(name) for name in expected} == expected


def _prose(page: Path) -> str:
    return CODE_BLOCK.sub("", page.read_text(encoding="utf-8"))


def _anchors(page: Path) -> set[str]:
    """The anchors that GitHub gives the headings of a page."""
    anchors: set[str] = set()
    for heading in HEADING.findall(_prose(page)):
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        slug = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
        anchor, count = slug, 0
        while anchor in anchors:
            count += 1
            anchor = f"{slug}-{count}"
        anchors.add(anchor)
    return anchors


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_links_lead_to_a_file_and_a_heading(page: Path) -> None:
    broken = []
    for link in LINK.findall(_prose(page)):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        if not target.exists() or (anchor and anchor not in _anchors(target)):
            broken.append(link)
    assert not broken
