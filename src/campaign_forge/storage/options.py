"""Options for a part of a text that wait for a person (ADR-061)."""

from __future__ import annotations

import json
import sqlite3
import uuid

from ..domain.artifacts import Artifact
from ..domain.campaign import VersionOrigin
from ..domain.refine import OptionSet, ProposalState
from ..domain.scope import Scope
from ..exceptions import ConflictError, NotFoundError
from .database import Database, now


class OptionStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(
        self,
        scope: Scope,
        *,
        campaign_id: str,
        item_id: str,
        run_id: str,
        origin: VersionOrigin,
        version: int,
        part: str,
        instruction: str,
        artifact: Artifact,
    ) -> None:
        """Keep what a run wrote until a person decides. One run fills one set, only once."""
        clean = self._database.clean
        with self._database.write() as conn:
            conn.execute(
                "INSERT INTO text_options (id, org_id, user_id, campaign_id, item_id, run_id, "
                "origin, version, part, instruction, artifact_json, state, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (run_id) DO NOTHING",
                (
                    f"opt-{uuid.uuid4().hex[:12]}",
                    *_owner(scope),
                    campaign_id,
                    item_id,
                    run_id,
                    origin.value,
                    version,
                    part,
                    clean(instruction),
                    json.dumps(clean(artifact.model_dump(mode="json"))),
                    ProposalState.OPEN.value,
                    now(),
                ),
            )

    def of_item(self, scope: Scope, item_id: str) -> list[OptionSet]:
        """The sets that still wait for a person, newest first."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM text_options WHERE item_id = ? AND org_id = ? AND user_id = ? "
                "AND state = ? ORDER BY created_at DESC, rowid DESC",
                (item_id, *_owner(scope), ProposalState.OPEN.value),
            ).fetchall()
        return [_option_set(row) for row in rows]

    def of_run(self, scope: Scope, run_id: str) -> OptionSet | None:
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM text_options WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run_id, *_owner(scope)),
            ).fetchone()
        return None if row is None else _option_set(row)

    def get(self, scope: Scope, item_id: str, set_id: str) -> OptionSet:
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM text_options "
                "WHERE id = ? AND item_id = ? AND org_id = ? AND user_id = ?",
                (set_id, item_id, *_owner(scope)),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Options {set_id!r} not found.")
        return _option_set(row)

    def decide(
        self, scope: Scope, set_id: str, state: ProposalState, *, version: int | None = None
    ) -> None:
        """Note what the person decided.

        Raises:
            ConflictError: if it was decided before.
        """
        with self._database.write() as conn:
            changed = conn.execute(
                "UPDATE text_options SET state = ?, applied_version = ? "
                "WHERE id = ? AND org_id = ? AND user_id = ? AND state = ?",
                (state.value, version, set_id, *_owner(scope), ProposalState.OPEN.value),
            ).rowcount
        if not changed:
            raise ConflictError("These options were used or dropped before.")


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id


def _option_set(row: sqlite3.Row) -> OptionSet:
    return OptionSet(
        id=row["id"],
        campaign_id=row["campaign_id"],
        item_id=row["item_id"],
        run_id=row["run_id"],
        origin=VersionOrigin(row["origin"]),
        version=row["version"],
        part=row["part"],
        instruction=row["instruction"],
        artifact=Artifact.model_validate_json(row["artifact_json"]),
        state=ProposalState(row["state"]),
        applied_version=row["applied_version"],
        created_at=row["created_at"],
    )
