"""Workflow definitions that callers saved, as JSON. The catalog checks what they mean."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from ..domain.scope import Scope
from .database import Database

_OWNED = "FROM custom_workflows WHERE org_id = ? AND user_id = ?"


class WorkflowStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def save(
        self, scope: Scope, workflow_id: str, definition: Mapping[str, Any], *, limit: int
    ) -> bool:
        """Add or replace a definition. ``False`` if it is new and ``scope`` has ``limit``.

        Configured secrets are removed from it.
        """
        text = json.dumps(self._database.clean(dict(definition)))
        moment = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self._database.write() as conn:
            ids = {row["id"] for row in conn.execute(f"SELECT id {_OWNED}", _owner(scope))}
            if workflow_id not in ids and len(ids) >= limit:
                return False
            conn.execute(
                "INSERT INTO custom_workflows (org_id, user_id, id, definition_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (org_id, user_id, id) DO UPDATE SET "
                "definition_json = excluded.definition_json, updated_at = excluded.updated_at",
                (*_owner(scope), workflow_id, text, moment),
            )
        return True

    def get(self, scope: Scope, workflow_id: str) -> str | None:
        with self._database.read() as conn:
            row = conn.execute(
                f"SELECT definition_json {_OWNED} AND id = ?", (*_owner(scope), workflow_id)
            ).fetchone()
        return None if row is None else str(row["definition_json"])

    def all(self, scope: Scope) -> dict[str, str]:
        """Every definition of ``scope`` by its id, in the order of the ids."""
        with self._database.read() as conn:
            rows = conn.execute(
                f"SELECT id, definition_json {_OWNED} ORDER BY id", _owner(scope)
            ).fetchall()
        return {row["id"]: row["definition_json"] for row in rows}

    def delete(self, scope: Scope, workflow_id: str) -> bool:
        """Whether there was one to delete."""
        with self._database.write(deletes=True) as conn:
            found = conn.execute(f"DELETE {_OWNED} AND id = ?", (*_owner(scope), workflow_id))
        return found.rowcount > 0

    def count(self, scope: Scope) -> int:
        return len(self.all(scope))

    def delete_scope(self, scope: Scope) -> int:
        """Delete every definition of ``scope``. Returns how many there were."""
        with self._database.write(deletes=True) as conn:
            return int(conn.execute(f"DELETE {_OWNED}", _owner(scope)).rowcount)


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id
