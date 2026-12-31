"""Saved audiences, and which campaigns took their text over (ADR-055)."""

from __future__ import annotations

import json
import sqlite3
import uuid

from pydantic import ValidationError

from ..domain.audience import Audience, AudienceProfile
from ..domain.campaign import AudienceUse
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConfigurationError, ConflictError, NotFoundError
from .database import Database, now

MAX_AUDIENCES_PER_SCOPE = 200


class AudienceStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self, scope: Scope) -> list[Audience]:
        """Every audience, by name."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM audiences WHERE org_id = ? AND user_id = ?", _owner(scope)
            ).fetchall()
        return sorted((_audience(row) for row in rows), key=lambda a: a.profile.name.casefold())

    def get(self, scope: Scope, audience_id: str) -> Audience:
        with self._database.read() as conn:
            return _audience(_row(conn, scope, audience_id))

    def create(self, scope: Scope, profile: AudienceProfile) -> Audience:
        """Store a new audience.

        Raises:
            ConflictError: if there is an audience with this name already.
        """
        audience_id = f"aud-{uuid.uuid4().hex[:12]}"
        content = self._json(profile)
        with self._database.write() as conn:
            (count,) = conn.execute(
                "SELECT count(*) FROM audiences WHERE org_id = ? AND user_id = ?", _owner(scope)
            ).fetchone()
            if count >= MAX_AUDIENCES_PER_SCOPE:
                raise CapacityError(f"You already have {count} audiences, which is the limit.")
            _check_name(conn, scope, content["name"])
            moment = now()
            conn.execute(
                "INSERT INTO audiences (id, org_id, user_id, name, profile_json, revision, "
                "created_at, updated_at, changed_by) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    audience_id,
                    *_owner(scope),
                    content["name"],
                    json.dumps(content),
                    moment,
                    moment,
                    scope.person,
                ),
            )
            return _audience(_row(conn, scope, audience_id))

    def change(
        self, scope: Scope, audience_id: str, profile: AudienceProfile, *, revision: int
    ) -> Audience:
        """Replace an audience. The campaigns that took its text over keep theirs.

        Raises:
            ConflictError: if ``revision`` is not the current one, or another audience has
                the new name.
        """
        content = self._json(profile)
        with self._database.write() as conn:
            row = _row(conn, scope, audience_id)
            if row["revision"] != revision:
                by = f" by {row['changed_by']}" if row["changed_by"] else ""
                raise ConflictError(
                    f"The audience was changed{by} after you opened it (revision "
                    f"{row['revision']}, yours is {revision}). Your change was not saved."
                )
            _check_name(conn, scope, content["name"], but=audience_id)
            if json.loads(row["profile_json"]) != content:
                conn.execute(
                    "UPDATE audiences SET name = ?, profile_json = ?, revision = revision + 1, "
                    "updated_at = ?, changed_by = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                    (
                        content["name"],
                        json.dumps(content),
                        now(),
                        scope.person,
                        audience_id,
                        *_owner(scope),
                    ),
                )
            return _audience(_row(conn, scope, audience_id))

    def delete(self, scope: Scope, audience_id: str) -> None:
        with self._database.write(deletes=True) as conn:
            _row(conn, scope, audience_id)
            conn.execute(
                "DELETE FROM audiences WHERE id = ? AND org_id = ? AND user_id = ?",
                (audience_id, *_owner(scope)),
            )

    def uses(self, scope: Scope) -> dict[str, int]:
        """How many campaigns took their audience from each one. Archived ones count too."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT audience_id, count(*) AS uses FROM campaigns "
                "WHERE org_id = ? AND user_id = ? AND audience_id IS NOT NULL "
                "GROUP BY audience_id",
                _owner(scope),
            ).fetchall()
        return {row["audience_id"]: row["uses"] for row in rows}

    def _json(self, profile: AudienceProfile) -> dict[str, object]:
        clean: dict[str, object] = self._database.clean(profile.model_dump(mode="json"))
        try:
            AudienceProfile.model_validate(clean)
        except ValidationError:  # "[REDACTED]" can be longer than the secret it replaces
            raise ConfigurationError(
                "A field with a key or password in it is too long. Remove the key."
            ) from None
        return clean


def check_audience(
    conn: sqlite3.Connection, scope: Scope, use: AudienceUse | None, *, known: AudienceUse | None
) -> None:
    """Refuse a campaign that names an audience which never existed for this tenant.

    ``known`` is the one that the campaign names already: it may have been deleted since, and
    that must not stop the other changes to the campaign.
    """
    if use is None or use == known:
        return
    row = conn.execute(
        "SELECT revision FROM audiences WHERE id = ? AND org_id = ? AND user_id = ?",
        (use.id, *_owner(scope)),
    ).fetchone()
    if row is None or use.revision > row["revision"]:
        raise ConfigurationError(f"Unknown audience {use.id!r} in revision {use.revision}.")


def _check_name(conn: sqlite3.Connection, scope: Scope, name: object, *, but: str = "") -> None:
    """In a list to choose from, two audiences with one name cannot be told apart."""
    rows = conn.execute(
        "SELECT name FROM audiences WHERE org_id = ? AND user_id = ? AND id != ?",
        (*_owner(scope), but),
    ).fetchall()
    if str(name).casefold() in {row["name"].casefold() for row in rows}:
        raise ConflictError(f"You have an audience with the name {name!r} already.")


def _row(conn: sqlite3.Connection, scope: Scope, audience_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM audiences WHERE id = ? AND org_id = ? AND user_id = ?",
        (audience_id, *_owner(scope)),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Audience {audience_id!r} not found.")
    return row


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id


def _audience(row: sqlite3.Row) -> Audience:
    return Audience(
        id=row["id"],
        profile=AudienceProfile.model_validate_json(row["profile_json"]),
        revision=row["revision"],
        updated_at=row["updated_at"],
    )
