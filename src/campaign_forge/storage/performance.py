"""Imported results, and what the user wants to reach with a campaign (ADR-056).

The rows of an import are never changed. For the same day and channel only the newest import
counts, so a file that overlaps an older one corrects it instead of counting a second time,
and deleting the newer one brings the older numbers back. The same numbers are in the list once:
if they come back after a newer import took their place, they take the place of the older copy.

What web analytics counted on the website is in rows of its own (ADR-074). An answer covers
whole days, so for each day the newest answer that was asked for it counts, also if a channel
is not in it any more. One that a newer answer covers completely is deleted: it can always be
asked for again.

Every query filters on the scope, as in :mod:`.campaigns`.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from datetime import date
from typing import Literal

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.performance import (
    MEASURES,
    Counts,
    Limit,
    Measurement,
    Metric,
    PerformanceImport,
    PerformanceRow,
    SiteRow,
    SiteSum,
    Source,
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
#: The website rows that count: those of a day that no newer answer was asked for.
_SITE_COUNTED = (
    f"WITH counted AS (SELECT * FROM website_rows AS r WHERE {_OWNED} AND NOT EXISTS ("
    "SELECT 1 FROM performance_imports AS i WHERE i.org_id = r.org_id "
    "AND i.user_id = r.user_id AND i.campaign_id = r.campaign_id AND i.source = 'ga4' "
    "AND i.number > r.number AND r.day BETWEEN i.first_day AND i.last_day)) "
)
#: Every table with something of an import, and its column with the id.
_PARTS = (
    ("performance_rows", "import_id"),
    ("website_rows", "import_id"),
    ("performance_imports", "id"),
)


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
            ConflictError: if the same rows are here already, and all of them count.
            CapacityError: if the campaign has too many imports.
        """
        clean = _once(self._database.clean)
        digest = _digest(rows)
        with self._database.write(deletes=True) as conn:
            self._refuse_same(conn, scope, campaign_id, digest)
            _delete_imports(conn, scope, campaign_id, "digest = ?", (digest,))
            import_id, number = self._new_import(
                conn,
                scope,
                campaign_id,
                source="file",
                name=name,
                digest=digest,
                rows=len(rows),
                skipped=skipped,
                days=(min(row.day for row in rows), max(row.day for row in rows)),
            )
            conn.executemany(
                "INSERT INTO performance_rows (import_id, org_id, user_id, campaign_id, number, "
                "day, channel, channel_key, tag, impressions, clicks, conversions, spend, "
                "revenue) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    (
                        import_id,
                        *_owner(scope, campaign_id),
                        number,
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

    def add_visits(
        self,
        scope: Scope,
        campaign_id: str,
        *,
        source: Source,
        name: str,
        rows: Sequence[SiteRow],
        days: tuple[date, date],
        limits: Sequence[Limit] = (),
        link_names: Sequence[str] = (),
    ) -> PerformanceImport:
        """Save what a service counted on the website, at least one row.

        Args:
            days: the first and the last day it was asked for.
            link_names: the names of the campaign in links that it was asked for.

        Raises:
            NotFoundError: if the campaign is not in the scope.
            ConflictError: if the same answer is here already, and no newer one is about its days.
            CapacityError: if the campaign has too many imports.
        """
        clean = _once(self._database.clean)
        digest = visits_digest(source, days, rows)
        with self._database.write(deletes=True) as conn:
            self._refuse_same(conn, scope, campaign_id, digest, limits, link_names)
            _delete_imports(
                conn,
                scope,
                campaign_id,
                "source = ? AND first_day >= ? AND last_day <= ?",
                (source, *(day.isoformat() for day in days)),
            )
            import_id, number = self._new_import(
                conn,
                scope,
                campaign_id,
                source=source,
                name=name,
                digest=digest,
                rows=len(rows),
                skipped=0,
                days=days,
                limits=limits,
                link_names=link_names,
            )
            conn.executemany(
                "INSERT INTO website_rows (import_id, org_id, user_id, campaign_id, number, "
                "day, channel, channel_key, tag, visits, key_events) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    (
                        import_id,
                        *_owner(scope, campaign_id),
                        number,
                        row.day.isoformat(),
                        clean(row.channel),
                        clean(row.channel).casefold(),
                        row.tag.casefold(),
                        row.visits,
                        row.key_events,
                    )
                    for row in rows
                ),
            )
            self._log(conn, scope, campaign_id, ActivityKind.RESULTS_IMPORTED, name)
            return self._imports(conn, scope, campaign_id)[0]

    def _new_import(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        *,
        source: Source,
        name: str,
        digest: str,
        rows: int,
        skipped: int,
        days: tuple[date, date],
        limits: Sequence[Limit] = (),
        link_names: Sequence[str] = (),
    ) -> tuple[str, int]:
        """The id and the number of a new import, whose rows come next."""
        count, last = conn.execute(
            f"SELECT count(*), coalesce(max(number), 0) FROM performance_imports WHERE {_OWNED}",
            _owner(scope, campaign_id),
        ).fetchone()
        if count >= MAX_IMPORTS_PER_CAMPAIGN:
            raise CapacityError(
                f"This campaign already has {count} imports, which is the limit. "
                "Delete one that a newer one replaces."
            )
        import_id = f"imp-{uuid.uuid4().hex[:12]}"
        conn.execute(
            "INSERT INTO performance_imports (id, org_id, user_id, campaign_id, number, "
            "source, name, digest, row_count, skipped, first_day, last_day, limits_json, "
            "names_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                import_id,
                *_owner(scope, campaign_id),
                last + 1,
                source,
                self._database.clean(name),
                digest,
                rows,
                skipped,
                *(day.isoformat() for day in days),
                json.dumps([limit.model_dump(mode="json") for limit in limits]),
                json.dumps([self._database.clean(name) for name in link_names]),
                now(),
            ),
        )
        return import_id, last + 1

    def imports(self, scope: Scope, campaign_id: str) -> list[PerformanceImport]:
        """Every import of the campaign, newest first."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._imports(conn, scope, campaign_id)

    def same(
        self, scope: Scope, campaign_id: str, rows: Sequence[PerformanceRow]
    ) -> PerformanceImport | None:
        """The import that has exactly these rows, whatever its file was called, if all of them
        count."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._same(conn, scope, campaign_id, _digest(rows))

    def same_visits(
        self,
        scope: Scope,
        campaign_id: str,
        digest: str,
        *,
        limits: Sequence[Limit] = (),
        link_names: Sequence[str] = (),
    ) -> PerformanceImport | None:
        """The import with this :func:`visits_digest`, these limits and these names, if no newer
        one is about its days. The same visits with fewer limits say more than before."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return self._same(conn, scope, campaign_id, digest, limits, link_names)

    def link_names(self, scope: Scope) -> dict[str, set[str]]:
        """The names in links that services were asked for, by the campaign."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT campaign_id, names_json FROM performance_imports "
                "WHERE org_id = ? AND user_id = ? AND source != 'file'",
                (scope.org_id, scope.user_id),
            ).fetchall()
        names: dict[str, set[str]] = {}
        for row in rows:
            names.setdefault(row["campaign_id"], set()).update(json.loads(row["names_json"]))
        return names

    def replaced(self, scope: Scope, campaign_id: str, rows: Sequence[PerformanceRow]) -> int:
        """How many rows that count now would not count beside these, but again without them. So
        the rows of an older copy are not among them: it would be gone."""
        clean = _once(self._database.clean)
        new = {(row.day.isoformat(), clean(row.channel).casefold()) for row in rows}
        owner = _owner(scope, campaign_id)
        with self._database.read() as conn:
            found = conn.execute(
                f"{_COUNTED} SELECT day, channel_key, count(*) FROM counted WHERE import_id NOT "
                f"IN (SELECT id FROM performance_imports WHERE {_OWNED} AND digest = ?) "
                "GROUP BY day, channel_key",
                (*owner * 3, _digest(rows)),
            ).fetchall()
        return sum(count for day, channel, count in found if (day, channel) in new)

    def replaced_visits(self, scope: Scope, campaign_id: str, days: tuple[date, date]) -> int:
        """How many website rows that count now would not count beside an answer for ``days``."""
        with self._database.read() as conn:
            (count,) = conn.execute(
                f"{_SITE_COUNTED} SELECT count(*) FROM counted WHERE day BETWEEN ? AND ?",
                (*_owner(scope, campaign_id), *(day.isoformat() for day in days)),
            ).fetchone()
        return int(count)

    def delete(self, scope: Scope, campaign_id: str, import_id: str) -> None:
        with self._database.write(deletes=True) as conn:
            check_campaign(conn, scope, campaign_id)
            row = conn.execute(
                f"SELECT name FROM performance_imports WHERE id = ? AND {_OWNED}",
                (import_id, *_owner(scope, campaign_id)),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Import {import_id!r} not found.")
            _delete(conn, scope, campaign_id, import_id)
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
        by_import = "SELECT import_id, count(*) FROM counted GROUP BY import_id"
        owner = _owner(scope, campaign_id)
        counted = dict(conn.execute(f"{_COUNTED} {by_import}", owner * 2).fetchall())
        counted |= dict(conn.execute(f"{_SITE_COUNTED} {by_import}", owner).fetchall())
        rows = conn.execute(
            f"SELECT * FROM performance_imports WHERE {_OWNED} ORDER BY number DESC", owner
        ).fetchall()
        return [_import(row, counted.get(row["id"], 0)) for row in rows]

    def _same(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        digest: str,
        limits: Sequence[Limit] = (),
        link_names: Sequence[str] = (),
    ) -> PerformanceImport | None:
        """The import that says all of this, if the page has its numbers and no newer ones."""
        row = conn.execute(
            f"SELECT id FROM performance_imports WHERE digest = ? AND {_OWNED}",
            (digest, *_owner(scope, campaign_id)),
        ).fetchone()
        if row is None:
            return None
        imports = self._imports(conn, scope, campaign_id)  # newest first
        place = next(at for at, entry in enumerate(imports) if entry.id == row["id"])
        found, newer = imports[place], imports[:place]
        names = {self._database.clean(name) for name in link_names}
        if (set(found.limits), set(found.link_names)) != (set(limits), names):
            return None
        return found if _still_counts(found, newer) else None

    def _refuse_same(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        digest: str,
        limits: Sequence[Limit] = (),
        link_names: Sequence[str] = (),
    ) -> None:
        check_campaign(conn, scope, campaign_id)
        if found := self._same(conn, scope, campaign_id, digest, limits, link_names):
            raise ConflictError(
                f"The same numbers are here already: {found.name}, imported on "
                f"{found.created_at:%Y-%m-%d}. Nothing was saved."
            )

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

    def visits(
        self, scope: Scope, campaign_id: str, by: Literal["channel", "day", "tag"]
    ) -> list[SiteSum]:
        """The website rows that count, added up by channel, by day or by the tag of the link."""
        group = _GROUPS[by]
        with self._database.read() as conn:
            rows = conn.execute(
                f"{_SITE_COUNTED} SELECT max({by}) AS name, count(*) AS row_count, "
                "sum(visits) AS visits, sum(key_events) AS key_events "
                f"FROM counted GROUP BY {group} ORDER BY {group}",
                _owner(scope, campaign_id),
            ).fetchall()
        return [
            SiteSum(
                name=row["name"],
                rows=row["row_count"],
                visits=row["visits"],
                key_events=row["key_events"],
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


def visits_digest(source: Source, days: tuple[date, date], rows: Sequence[SiteRow]) -> str:
    """The same for the same answer to the same question. No visits in a week is an answer too,
    so the days are part of it."""
    lines = sorted(
        json.dumps(
            [row.day.isoformat(), row.channel.casefold(), row.tag.casefold()]
            + [float(row.visits), float(row.key_events)]
        )
        for row in rows
    )
    asked = json.dumps([source, *(day.isoformat() for day in days)])
    return hashlib.sha256("\n".join([asked, *lines]).encode("ascii")).hexdigest()


def _still_counts(entry: PerformanceImport, newer: Sequence[PerformanceImport]) -> bool:
    """If the page has all that is in this import. An answer of a service is also about days on
    which nobody came. They have no row, so a newer answer about them does not show in
    ``counted``."""
    if entry.source == "file":
        return entry.counted == entry.rows
    return not any(
        other.source == entry.source
        and other.first_day <= entry.last_day
        and entry.first_day <= other.last_day
        for other in newer
    )


def _delete_imports(
    conn: sqlite3.Connection, scope: Scope, campaign_id: str, which: str, values: Sequence[str]
) -> None:
    """Delete the imports for which the condition ``which`` is true, with their rows."""
    found = conn.execute(
        f"SELECT id FROM performance_imports WHERE {_OWNED} AND {which}",
        (*_owner(scope, campaign_id), *values),
    ).fetchall()
    for row in found:
        _delete(conn, scope, campaign_id, row["id"])


def _delete(conn: sqlite3.Connection, scope: Scope, campaign_id: str, import_id: str) -> None:
    for table, key in _PARTS:
        conn.execute(
            f"DELETE FROM {table} WHERE {key} = ? AND {_OWNED}",
            (import_id, *_owner(scope, campaign_id)),
        )


def _import(row: sqlite3.Row, counted: int) -> PerformanceImport:
    return PerformanceImport(
        id=row["id"],
        campaign_id=row["campaign_id"],
        number=row["number"],
        source=row["source"],
        name=row["name"],
        rows=row["row_count"],
        counted=counted,
        skipped=row["skipped"],
        first_day=row["first_day"],
        last_day=row["last_day"],
        limits=json.loads(row["limits_json"]),
        link_names=json.loads(row["names_json"]),
        created_at=row["created_at"],
    )
