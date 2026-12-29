"""Imported results, and what the user wants to reach with a campaign (ADR-056).

The rows of an import are never changed. For the same day and channel only the newest import
counts, so a file that overlaps an older one corrects it instead of counting a second time,
and deleting the newer one brings the older numbers back.

Every query filters on the scope, as in :mod:`.campaigns`.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from typing import Literal

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.performance import (
    MEASURES,
    Counts,
    Measurement,
    Metric,
    PerformanceImport,
    PerformanceRow,
    Summed,
)
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConflictError, NotFoundError
from .activity import log
from .database import Database, now
from .scoped import check_campaign, touch

MAX_IMPORTS_PER_CAMPAIGN = 50
MAX_ROWS_PER_IMPORT = 20_000

_OWNED = "org_id = ? AND user_id = ? AND campaign_id = ?"
#: The rows that count: those of the newest import with their day and channel.
_COUNTED = (
    f"WITH newest AS (SELECT day, channel_key, max(number) AS number FROM performance_rows "
    f"WHERE {_OWNED} GROUP BY day, channel_key), "
    "counted AS (SELECT r.* FROM performance_rows AS r JOIN newest AS n ON r.day = n.day "
    "AND r.channel_key = n.channel_key AND r.number = n.number "
    "WHERE r.org_id = ? AND r.user_id = ? AND r.campaign_id = ?) "
)
#: A number that one of the rows does not have is NULL.
_SUMS = ", ".join(
    f"CASE WHEN count({name}) = count(*) THEN sum({name}) END AS {name}, "
    f"sum({name}) AS known_{name}"
    for name in MEASURES
)
_GROUPS = {"channel": "channel_key", "day": "day", "tag": "tag"}


class PerformanceStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ #
    # Imports
    # ------------------------------------------------------------------ #
    def add(
        self,
        scope: Scope,
        campaign_id: str,
        *,
        name: str,
        rows: Sequence[PerformanceRow],
        skipped: int,
    ) -> PerformanceImport:
        """Save the rows of a file, at least one.

        Raises:
            NotFoundError: if the campaign is not in the scope.
            ConflictError: if the same rows were imported already.
            CapacityError: if the campaign has too many imports.
        """
        import_id = f"imp-{uuid.uuid4().hex[:12]}"
        clean = _once(self._database.clean)
        with self._database.write() as conn:
            check_campaign(conn, scope, campaign_id)
            if found := self._same(conn, scope, campaign_id, rows):
                raise ConflictError(
                    f"The same numbers are here already: {found.name}, imported on "
                    f"{found.created_at:%Y-%m-%d}. Nothing was saved."
                )
            count, last = conn.execute(
                "SELECT count(*), coalesce(max(number), 0) FROM performance_imports "
                f"WHERE {_OWNED}",
                _owner(scope, campaign_id),
            ).fetchone()
            if count >= MAX_IMPORTS_PER_CAMPAIGN:
                raise CapacityError(
                    f"This campaign already has {count} imports, which is the limit. "
                    "Delete one that a newer one replaces."
                )
            conn.execute(
                "INSERT INTO performance_imports (id, org_id, user_id, campaign_id, number, "
                "name, digest, row_count, skipped, first_day, last_day, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    import_id,
                    *_owner(scope, campaign_id),
                    last + 1,
                    clean(name),
                    _digest(rows),
                    len(rows),
                    skipped,
                    min(row.day for row in rows).isoformat(),
                    max(row.day for row in rows).isoformat(),
                    now(),
                ),
            )
            conn.executemany(
                "INSERT INTO performance_rows (import_id, org_id, user_id, campaign_id, number, "
                "day, channel, channel_key, tag, impressions, clicks, conversions, spend, "
                "revenue) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    (
                        import_id,
                        *_owner(scope, campaign_id),
                        last + 1,
                        row.day.isoformat(),
                        clean(row.channel),
                        clean(row.channel).casefold(),
                        clean(row.tag).casefold(),
                        *(getattr(row, measure) for measure in MEASURES),
                    )
                    for row in rows
                ),
            )
            self._log(conn, scope, campaign_id, ActivityKind.RESULTS_IMPORTED, name)
            return self._imports(conn, scope, campaign_id)[0]

    def imports(self, scope: Scope, campaign_id: str) -> list[PerformanceImport]:
        """Every import of the campaign, newest first."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._imports(conn, scope, campaign_id)

    def same(
        self, scope: Scope, campaign_id: str, rows: Sequence[PerformanceRow]
    ) -> PerformanceImport | None:
        """The import that has exactly these rows, whatever its file was called."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._same(conn, scope, campaign_id, rows)

    def replaced(self, scope: Scope, campaign_id: str, rows: Sequence[PerformanceRow]) -> int:
        """How many rows that count now would not count beside these."""
        clean = _once(self._database.clean)
        new = {(row.day.isoformat(), clean(row.channel).casefold()) for row in rows}
        with self._database.read() as conn:
            found = conn.execute(
                f"{_COUNTED} SELECT day, channel_key, count(*) FROM counted "
                "GROUP BY day, channel_key",
                _owner(scope, campaign_id) * 2,
            ).fetchall()
        return sum(count for day, channel, count in found if (day, channel) in new)

    def delete(self, scope: Scope, campaign_id: str, import_id: str) -> None:
        with self._database.write(deletes=True) as conn:
            check_campaign(conn, scope, campaign_id)
            row = conn.execute(
                f"SELECT name FROM performance_imports WHERE id = ? AND {_OWNED}",
                (import_id, *_owner(scope, campaign_id)),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Import {import_id!r} not found.")
            for table, key in (("performance_rows", "import_id"), ("performance_imports", "id")):
                conn.execute(
                    f"DELETE FROM {table} WHERE {key} = ? AND {_OWNED}",
                    (import_id, *_owner(scope, campaign_id)),
                )
            self._log(conn, scope, campaign_id, ActivityKind.IMPORT_DELETED, row["name"])

    def _log(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        kind: ActivityKind,
        name: str,
    ) -> None:
        log(conn, self._database, scope, campaign_id, ActivityEntry(kind=kind, note=name))
        touch(conn, scope, campaign_id, now())

    @staticmethod
    def _imports(
        conn: sqlite3.Connection, scope: Scope, campaign_id: str
    ) -> list[PerformanceImport]:
        counted = dict(
            conn.execute(
                f"{_COUNTED} SELECT import_id, count(*) FROM counted GROUP BY import_id",
                _owner(scope, campaign_id) * 2,
            ).fetchall()
        )
        rows = conn.execute(
            f"SELECT * FROM performance_imports WHERE {_OWNED} ORDER BY number DESC",
            _owner(scope, campaign_id),
        ).fetchall()
        return [_import(row, counted.get(row["id"], 0)) for row in rows]

    def _same(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        rows: Sequence[PerformanceRow],
    ) -> PerformanceImport | None:
        row = conn.execute(
            f"SELECT id FROM performance_imports WHERE digest = ? AND {_OWNED}",
            (_digest(rows), *_owner(scope, campaign_id)),
        ).fetchone()
        if row is None:
            return None
        return next(i for i in self._imports(conn, scope, campaign_id) if i.id == row["id"])

    # ------------------------------------------------------------------ #
    # Sums
    # ------------------------------------------------------------------ #
    def sums(
        self, scope: Scope, campaign_id: str, by: Literal["channel", "day", "tag"]
    ) -> list[Summed]:
        """The rows that count, added up by channel, by day or by the tag of their link."""
        group = _GROUPS[by]
        with self._database.read() as conn:
            rows = conn.execute(
                f"{_COUNTED} SELECT max({by}) AS name, count(*) AS row_count, "
                f"count(DISTINCT channel_key) AS channels, {_SUMS} "
                f"FROM counted GROUP BY {group} ORDER BY {group}",
                _owner(scope, campaign_id) * 2,
            ).fetchall()
        return [
            Summed(
                name=row["name"],
                rows=row["row_count"],
                channels=row["channels"],
                known=Counts(**{measure: row[f"known_{measure}"] for measure in MEASURES}),
                **{measure: row[measure] for measure in MEASURES},
            )
            for row in rows
        ]

    # ------------------------------------------------------------------ #
    # Targets and the landing page
    # ------------------------------------------------------------------ #
    def measurement(self, scope: Scope, campaign_id: str) -> Measurement:
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._measurement(conn, scope, campaign_id)

    def set_target(
        self, scope: Scope, campaign_id: str, metric: Metric, value: float | None
    ) -> Measurement:
        """Set one target, or remove it with ``None``. The others stay as they are."""

        def change(current: Measurement) -> Measurement:
            targets = {m: v for m, v in current.targets.items() if m != metric}
            if value is not None:
                targets[metric] = value
            return current.model_copy(update={"targets": targets})

        return self._change(scope, campaign_id, change)

    def set_landing_url(self, scope: Scope, campaign_id: str, url: str) -> Measurement:
        clean = self._database.clean(url)
        return self._change(
            scope, campaign_id, lambda current: current.model_copy(update={"landing_url": clean})
        )

    def _change(
        self, scope: Scope, campaign_id: str, change: Callable[[Measurement], Measurement]
    ) -> Measurement:
        with self._database.write() as conn:
            check_campaign(conn, scope, campaign_id)
            changed = change(self._measurement(conn, scope, campaign_id))
            conn.execute(
                "INSERT INTO campaign_measurement (campaign_id, org_id, user_id, landing_url, "
                "targets_json) VALUES (?, ?, ?, ?, ?) ON CONFLICT (campaign_id) DO UPDATE SET "
                "landing_url = excluded.landing_url, targets_json = excluded.targets_json",
                (
                    campaign_id,
                    scope.org_id,
                    scope.user_id,
                    changed.landing_url,
                    json.dumps(changed.targets),
                ),
            )
            touch(conn, scope, campaign_id, now())
        return changed

    @staticmethod
    def _measurement(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> Measurement:
        row = conn.execute(
            f"SELECT landing_url, targets_json FROM campaign_measurement WHERE {_OWNED}",
            _owner(scope, campaign_id),
        ).fetchone()
        if row is None:
            return Measurement()
        return Measurement(landing_url=row["landing_url"], targets=json.loads(row["targets_json"]))


def copy_landing_page(
    conn: sqlite3.Connection, scope: Scope, campaign_id: str, copy_id: str
) -> None:
    """Give the copy of a campaign the same landing page. Its targets are for another time, so
    they stay behind like the results."""
    conn.execute(
        "INSERT INTO campaign_measurement (campaign_id, org_id, user_id, landing_url, "
        "targets_json) SELECT ?, org_id, user_id, landing_url, '{}' FROM campaign_measurement "
        f"WHERE landing_url != '' AND {_OWNED}",
        (copy_id, *_owner(scope, campaign_id)),
    )


def _owner(scope: Scope, campaign_id: str) -> tuple[str, str, str]:
    return scope.org_id, scope.user_id, campaign_id


def _once(clean: Callable[[str], str]) -> Callable[[str], str]:
    """``clean``, but only once for each text: a file repeats its few names in every row."""
    seen: dict[str, str] = {}

    def remembered(text: str) -> str:
        if text not in seen:
            seen[text] = clean(text)
        return seen[text]

    return remembered


def _digest(rows: Sequence[PerformanceRow]) -> str:
    """The same for the same numbers, also in another order or saved in another format."""
    lines = sorted(
        json.dumps(
            [
                row.day.isoformat(),
                row.channel.casefold(),
                row.tag.casefold(),
                *(None if v is None else float(v) for v in (getattr(row, m) for m in MEASURES)),
            ]
        )
        for row in rows
    )
    return hashlib.sha256("\n".join(lines).encode("ascii")).hexdigest()


def _import(row: sqlite3.Row, counted: int) -> PerformanceImport:
    return PerformanceImport(
        id=row["id"],
        campaign_id=row["campaign_id"],
        number=row["number"],
        name=row["name"],
        rows=row["row_count"],
        counted=counted,
        skipped=row["skipped"],
        first_day=row["first_day"],
        last_day=row["last_day"],
        created_at=row["created_at"],
    )
