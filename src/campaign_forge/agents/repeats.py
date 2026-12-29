"""Items of one text that say the same, such as two emails with one body (ADR-059).

A small model that has many rules and few facts finds one safe text and writes it into every
email. The critic saw that in a live run, but one "no" among its answers does not send a text
back. So code compares the words of the items, and the writer is asked once more.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..domain.brand import BrandProfile
from ..domain.wording import Wording

#: The lists whose items each say something of their own: the field that says it (none: the item
#: is a text itself), and what one item is called. Not here: headlines and subject lines, which
#: are too short to compare, and repurposed pieces, which say one thing in several formats.
_ITEMS: dict[str, tuple[str | None, str]] = {
    "emails": ("body", "email"),
    "variants": ("primary_text", "ad"),
    "posts": ("caption", "post"),
    "benefits": ("text", "benefit"),
    "faq": ("answer", "answer"),
    "bullets": (None, "bullet"),
}
#: No contract allows more items. A text that is checked while a person writes can have more.
_MAX_ITEMS = 50


@dataclass(frozen=True)
class Repeat:
    """An item that says the same as an earlier one."""

    #: The two fields, such as ``emails.2.body`` and ``emails.0.body``.
    path: str
    earlier_path: str
    #: What the two items are called, such as "email 3" and "email 1".
    item: str
    earlier: str

    @property
    def message(self) -> str:
        return f"{self.item} says the same as {self.earlier}"


def repeatable(
    brand: BrandProfile | None, product_name: str, key_messages: Iterable[str]
) -> tuple[str, ...]:
    """What may be in every item: the product, and what the brand and the brief ask for."""
    required = [sentence.text for sentence in brand.disclaimers] if brand else []
    return (*required, *key_messages, product_name)


def repeats_in(data: Mapping[str, Any], may_repeat: Iterable[str] = ()) -> list[Repeat]:
    """Each item that says the same as an earlier one, with the first such one.

    ``may_repeat`` (see :func:`repeatable`) does not count. The same words on another platform
    are no repeat: its readers are others.
    """
    allowed = tuple(may_repeat)
    found = []
    for name, (field, noun) in _ITEMS.items():
        items = data.get(name)
        if not isinstance(items, list):
            continue
        said = [_said(item, field) for item in items[:_MAX_ITEMS]]
        texts = [(platform, Wording(text, allowed)) for platform, text in said]
        end = f".{field}" if field else ""
        for number, (platform, text) in enumerate(texts):
            for before, (other_platform, other) in enumerate(texts[:number]):
                if platform == other_platform and text.same_as(other):
                    found.append(
                        Repeat(
                            f"{name}.{number}{end}",
                            f"{name}.{before}{end}",
                            f"{noun} {number + 1}",
                            f"{noun} {before + 1}",
                        )
                    )
                    break
    return found


def _said(item: Any, field: str | None) -> tuple[str, str]:
    """Where an item is shown, and what it says ("" for one of another kind of result)."""
    if isinstance(item, Mapping):
        text = item.get(field) if field else None
        return str(item.get("platform", "")).casefold(), text if isinstance(text, str) else ""
    return "", item if isinstance(item, str) and field is None else ""
