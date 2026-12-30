"""Which tables hold what belongs to a campaign or to a tenant, so that nothing outlives it.

A new table with a ``campaign_id`` or an ``item_id`` is added to :data:`CAMPAIGN_TABLES`, any
other table with a tenant to :data:`TENANT_TABLES`. A test compares both with the database.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from ..domain.scope import Scope

#: Everything that belongs to one campaign and goes with it. A table that is found through
#: another one comes before it.
CAMPAIGN_TABLES: tuple[str, ...] = (
    "content_versions",
    "content_items",
    "campaign_runs",
    "facts",
    "approvals",
    "accepted_notes",
    "activity",
    "brand_checks",
    "performance_rows",
    "website_rows",
    "performance_imports",
    "campaign_measurement",
    "webhook_deliveries",
    "text_options",
    "assistant_turns",
    "assistant_proposals",
    "campaign_sources",
)
#: What belongs to the tenant as a whole.
TENANT_TABLES: tuple[str, ...] = (
    "campaigns",
    "audiences",
    "browser_sessions",
    "members",
    "custom_workflows",
    "answered_suggestions",
)

#: Tables that name a run which is in no store and goes with its answer (ADR-062).
_RUNS_IN_MEMORY = frozenset({"assistant_turns"})
#: How the rows of a campaign are found in a table without a ``campaign_id``.
_FOUND_THROUGH = {
    "content_versions": "item_id IN (SELECT id FROM content_items WHERE campaign_id = ?)",
}


def _rows_of(table: str) -> str:
    belongs = _FOUND_THROUGH.get(table, "campaign_id = ?")
    return f"{table} WHERE org_id = ? AND user_id = ? AND {belongs}"


def campaign_runs_of(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> set[str]:
    """The id of every run that any table notes for the campaign, if it has a record."""
    return {
        row["run_id"]
        for table in _tables_with(conn, "run_id")
        if table not in _RUNS_IN_MEMORY
        for row in conn.execute(
            f"SELECT DISTINCT run_id FROM {_rows_of(table)} AND run_id IS NOT NULL",
            (scope.org_id, scope.user_id, campaign_id),
        )
    }


def _tables_with(conn: sqlite3.Connection, column: str) -> Iterator[str]:
    for table in CAMPAIGN_TABLES:
        if any(row["name"] == column for row in conn.execute(f"PRAGMA table_info({table})")):
            yield table


def delete_campaign_rows(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> None:
    for table in CAMPAIGN_TABLES:
        conn.execute(f"DELETE FROM {_rows_of(table)}", (scope.org_id, scope.user_id, campaign_id))
    conn.execute(
        "DELETE FROM campaigns WHERE id = ? AND org_id = ? AND user_id = ?",
        (campaign_id, scope.org_id, scope.user_id),
    )


def delete_tenant_rows(conn: sqlite3.Connection, scope: Scope) -> None:
    for table in (*CAMPAIGN_TABLES, *TENANT_TABLES):
        conn.execute(
            f"DELETE FROM {table} WHERE org_id = ? AND user_id = ?", (scope.org_id, scope.user_id)
        )
