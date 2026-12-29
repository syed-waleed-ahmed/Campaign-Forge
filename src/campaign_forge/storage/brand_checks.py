"""Which brand checks were run for a campaign (ADR-055). The results are in the run records."""

from __future__ import annotations

import sqlite3

from ..domain.scope import Scope
from ..exceptions import ConflictError, NotFoundError
from .database import Database, now


class BrandCheckStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, scope: Scope, campaign_id: str, run_id: str, *, after: str | None) -> None:
        """Note a check that is about to start. ``after`` is the newest one the caller knows.

        Raises:
            NotFoundError: if there is no such campaign.
            ConflictError: if another check was started since.
        """
        owner = (scope.org_id, scope.user_id)
        with self._database.write() as conn:
            found = conn.execute(
                "SELECT 1 FROM campaigns WHERE id = ? AND org_id = ? AND user_id = ?",
                (campaign_id, *owner),
            ).fetchone()
            if found is None:
                raise NotFoundError(f"Campaign {campaign_id!r} not found.")
            if _newest(conn, scope, campaign_id) != after:
                raise ConflictError("Another brand check was started meanwhile.")
            conn.execute(
                "INSERT INTO brand_checks (run_id, org_id, user_id, campaign_id, started_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (run_id, *owner, campaign_id, now()),
            )

    def remove(self, scope: Scope, run_id: str) -> None:
        """Forget a check that could not start."""
        with self._database.write() as conn:
            conn.execute(
                "DELETE FROM brand_checks WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run_id, scope.org_id, scope.user_id),
            )

    def newest(self, scope: Scope, campaign_id: str) -> str | None:
        """The run of the last check that was started on its own."""
        with self._database.read() as conn:
            return _newest(conn, scope, campaign_id)

    def runs(self, scope: Scope, campaign_id: str, *, limit: int) -> list[str]:
        """The runs that can have a brand check in them, newest first: the checks, and the
        runs that wrote the texts."""
        who = (scope.org_id, scope.user_id, campaign_id)
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT run_id, started_at FROM brand_checks "
                "WHERE org_id = ? AND user_id = ? AND campaign_id = ? "
                "UNION SELECT run_id, started_at FROM campaign_runs "
                "WHERE org_id = ? AND user_id = ? AND campaign_id = ? "
                "ORDER BY started_at DESC LIMIT ?",
                (*who, *who, limit),
            ).fetchall()
        return [row["run_id"] for row in rows]


def _newest(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> str | None:
    row = conn.execute(
        "SELECT run_id FROM brand_checks WHERE org_id = ? AND user_id = ? "
        "AND campaign_id = ? ORDER BY started_at DESC LIMIT 1",
        (scope.org_id, scope.user_id, campaign_id),
    ).fetchone()
    return None if row is None else str(row["run_id"])
