"""Which campaign a run belongs to, and which of its results became campaign texts.

Only reads the tables of :class:`~campaign_forge.storage.campaigns.CampaignStore`. The runs
themselves are in the run store, which can be another file or a folder.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from ..domain.scope import Scope
from .database import Database


@dataclass(frozen=True)
class CampaignLink:
    id: str
    name: str


@dataclass(frozen=True)
class TextLink:
    """The version of a campaign text that a result of a run became."""

    item_id: str
    number: int


class RunLinks:
    def __init__(self, database: Database) -> None:
        self._database = database

    def campaigns(self, scope: Scope, run_ids: Collection[str]) -> dict[str, CampaignLink]:
        """The campaign of each run that generated for one, or that checked its brand."""
        if not run_ids:
            return {}
        marks = ", ".join("?" * len(run_ids))
        with self._database.read() as conn:
            rows = conn.execute(
                " UNION ".join(
                    f"SELECT r.run_id, c.id, c.name FROM {table} AS r "
                    "JOIN campaigns AS c ON c.id = r.campaign_id "
                    "WHERE r.org_id = ? AND r.user_id = ? AND c.org_id = ? AND c.user_id = ? "
                    f"AND r.run_id IN ({marks})"
                    for table in ("campaign_runs", "brand_checks")
                ),
                (scope.org_id, scope.user_id, scope.org_id, scope.user_id, *run_ids) * 2,
            ).fetchall()
        return {row["run_id"]: CampaignLink(row["id"], row["name"]) for row in rows}

    def texts(self, scope: Scope, run_id: str) -> dict[str, TextLink]:
        """The campaign texts that the run wrote, by the id of the result they came from."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT output_id, item_id, number FROM content_versions "
                "WHERE run_id = ? AND org_id = ? AND user_id = ? AND output_id IS NOT NULL",
                (run_id, scope.org_id, scope.user_id),
            ).fetchall()
        return {row["output_id"]: TextLink(row["item_id"], row["number"]) for row in rows}

    def started(self, scope: Scope, run_ids: Collection[str]) -> dict[str, datetime]:
        """When each of these runs started, if a campaign that still exists started it."""
        if not run_ids:
            return {}
        marks = ", ".join("?" * len(run_ids))
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT run_id, started_at FROM campaign_runs "
                f"WHERE org_id = ? AND user_id = ? AND run_id IN ({marks})",
                (scope.org_id, scope.user_id, *run_ids),
            ).fetchall()
        return {row["run_id"]: datetime.fromisoformat(row["started_at"]) for row in rows}
