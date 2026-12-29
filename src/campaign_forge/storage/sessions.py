"""Browser sessions: who is signed in, by the hash of a random token.

The token itself is only in the browser's cookie, so a copy of the database signs nobody in.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from ..domain.scope import Scope
from .database import Database


class SessionStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, token: str, scope: Scope, *, created_at: datetime, expires_at: datetime) -> None:
        with self._database.write() as conn:
            conn.execute("DELETE FROM browser_sessions WHERE expires_at <= ?", (_text(created_at),))
            conn.execute(
                "INSERT INTO browser_sessions (token_hash, org_id, user_id, created_at, "
                "expires_at) VALUES (?, ?, ?, ?, ?)",
                (_hash(token), scope.org_id, scope.user_id, _text(created_at), _text(expires_at)),
            )

    def find(self, token: str, *, at: datetime) -> tuple[Scope, datetime] | None:
        """The owner of the session and when it ends, or ``None`` if there is none at ``at``."""
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT org_id, user_id, expires_at FROM browser_sessions "
                "WHERE token_hash = ? AND expires_at > ?",
                (_hash(token), _text(at)),
            ).fetchone()
        if row is None:
            return None
        scope = Scope(org_id=row["org_id"], user_id=row["user_id"])
        return scope, datetime.fromisoformat(row["expires_at"])

    def delete(self, token: str) -> None:
        with self._database.write() as conn:
            conn.execute("DELETE FROM browser_sessions WHERE token_hash = ?", (_hash(token),))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _text(moment: datetime) -> str:
    # One format and one time zone, so that texts sort like the moments they stand for.
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")
