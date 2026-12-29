"""The campaign table: search, filters, order, and pages that miss nothing.

A page starts after the last campaign of the page before, by its sort value and its id, so
campaigns that come or go do not shift it. A campaign that changes between two pages can move
over that place, for example to the top when the last change comes first. So a page also says
up to which change it was read, and the next one begins with every campaign that changed since
and is now before its start. A campaign can therefore come twice, the second time in its newer
state, but never not at all.
"""

from __future__ import annotations

import sqlite3
import unicodedata

from ..domain.listing import CampaignQuery, CampaignSort, Position
from ..domain.scope import Scope
from ..security.untrusted import strip_invisible

MAX_SEARCH_WORDS = 10

_VALUES: dict[CampaignSort, str] = {
    "updated": "updated_at",
    "name": "cf_fold(name)",
    "created": "created_at",
}


def fold(text: str) -> str:
    """``text`` for comparing: without accents and hidden signs, and without upper and lower case.

    A name that was copied can bring hidden signs along, such as the marks of a text that is
    written from right to left, and nobody would find out why it is not found.
    """
    parts = unicodedata.normalize("NFKD", strip_invisible(text))
    return "".join(c for c in parts if not unicodedata.combining(c)).casefold()


def add_functions(conn: sqlite3.Connection) -> None:
    """Make :func:`fold` known to the queries on this connection."""
    conn.create_function("cf_fold", 1, fold, deterministic=True)


def select_page(
    conn: sqlite3.Connection,
    scope: Scope,
    query: CampaignQuery,
    *,
    limit: int,
    after: Position | None,
) -> tuple[list[sqlite3.Row], Position | None]:
    """The rows of a page, and where the next one starts. ``after`` is the end of the page before.

    A page has up to ``limit`` rows, and more only if campaigns changed since the page before.
    """
    value = _VALUES[query.sort]
    down = query.sort != "name"
    place = f"({value}, id) {'<' if down else '>'} (?, ?)"
    order = "ORDER BY {0} {1}, id {1}".format(value, "DESC" if down else "ASC")
    matches, values = _conditions(scope, query)
    select = f"SELECT *, {value} AS sort_value FROM campaigns WHERE {matches}"
    # First: what changes from here on is newer than ``seen``, so the next page brings it.
    (seen,) = conn.execute(
        "SELECT coalesce(max(updated_at), '') FROM campaigns WHERE org_id = ? AND user_id = ?",
        (scope.org_id, scope.user_id),
    ).fetchone()
    changed: list[sqlite3.Row] = []
    start: tuple[str, ...] = ()
    if after is not None:
        start = (after.value, after.id)
        changed = conn.execute(
            f"{select} AND updated_at > ? AND NOT {place} {order}", (*values, after.seen, *start)
        ).fetchall()
    rows = conn.execute(
        f"{select} {f'AND {place}' if start else ''} {order} LIMIT ?", (*values, *start, limit + 1)
    ).fetchall()
    end = rows[limit - 1] if len(rows) > limit else None
    return [*changed, *rows[:limit]], Position(end["sort_value"], end["id"], seen) if end else None


def _conditions(scope: Scope, query: CampaignQuery) -> tuple[str, list[str]]:
    conditions = ["org_id = ?", "user_id = ?"]
    values = [scope.org_id, scope.user_id]
    conditions.append(f"archived_at IS {'NOT ' if query.archived else ''}NULL")
    if query.status is not None:
        conditions.append("status = ?")
        values.append(query.status.value)
    if query.workflow is not None:
        conditions.append("workflow = ?")
        values.append(query.workflow)
    for word in fold(query.search).split()[:MAX_SEARCH_WORDS]:
        conditions.append(
            "instr(cf_fold(name || ' ' || json_extract(brief_json, '$.product_name')), ?) > 0"
        )
        values.append(word)
    return " AND ".join(conditions), values
