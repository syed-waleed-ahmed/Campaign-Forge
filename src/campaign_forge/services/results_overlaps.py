"""Numbers of a file and of a service that can be the same ones (ADR-075).

A file has the numbers of a channel by day, and a service the total of each post. Both count,
because only a person knows if they are about the same posts: a file can as well have the ads of
the channel. So it is said where that is possible, and nothing is decided here.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..domain.performance import Counts, Measure, ServiceRow, Source

#: What a service gives for a post or an email. Other numbers of a file are only in the file.
_MEASURES: tuple[Measure, ...] = ("impressions", "clicks")


@dataclass(frozen=True)
class Overlap:
    """A channel with a number above 0 from a file and from a service."""

    source: Source
    service: str
    #: What the service calls the channel, and what the file does. They differ if only the same
    #: text is in both.
    channel: str
    in_file: str
    #: The texts that both name, in this channel.
    tags: tuple[str, ...]


@dataclass
class _There:
    """What a service has in one of its channels, or of one text in it."""

    row: ServiceRow
    counted: set[Measure]


def find_overlaps(
    files: Iterable[tuple[str, str, Counts]], services: Iterable[ServiceRow]
) -> tuple[Overlap, ...]:
    """``files``: the channel, the tag and the numbers of each row or group of rows."""
    by_channel: dict[str, dict[str, _There]] = {}
    by_text: dict[str, dict[str, _There]] = {}
    for row in services:
        key = f"{row.source} {row.channel.casefold()}"
        for places, name in ((by_channel, row.channel.casefold()), (by_text, row.tag.casefold())):
            there = places.setdefault(name, {}).setdefault(key, _There(row, set()))
            there.counted |= _counted(row)
    found: dict[tuple[str, str], tuple[ServiceRow, str, set[str]]] = {}
    for channel, tag, counts in files:
        for places, name in ((by_channel, channel.casefold()), (by_text, tag.casefold())):
            for key, there in places.get(name, {}).items() if name else ():
                if there.counted & _counted(counts):
                    pair = found.setdefault((key, channel.casefold()), (there.row, channel, set()))
                    if places is by_text:
                        pair[2].add(name)
    return tuple(
        Overlap(row.source, row.service, row.channel, channel, tuple(sorted(tags)))
        for _, (row, channel, tags) in sorted(found.items(), key=lambda entry: entry[0])
    )


def _counted(counts: Counts) -> set[Measure]:
    """The numbers above 0. A 0 can be in a total twice without a difference."""
    return {measure for measure in _MEASURES if getattr(counts, measure)}
