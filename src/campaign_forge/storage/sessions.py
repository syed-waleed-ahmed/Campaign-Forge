"""Browser sessions: who is signed in, by the hash of a random token.

The token itself is only in the browser's cookie, so a copy of the database signs nobody in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..domain.members import Member
from ..domain.scope import Scope
from .database import Database
from .members import as_text, hash_of, member_of


@dataclass(frozen=True)
class StoredSession:
    started_at: datetime
    expires_at: datetime
    #: The session that asks for the list.
    current: bool


class SessionStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, token: str, scope: Scope, *, created_at: datetime, expires_at: datetime) -> None:
        with self._database.write() as conn:
            conn.execute(
                "DELETE FROM browser_sessions WHERE expires_at <= ?", (as_text(created_at),)
            )
            conn.execute(
                "INSERT INTO browser_sessions (token_hash, org_id, user_id, created_at, "
                "expires_at) VALUES (?, ?, ?, ?, ?)",
                (
                    hash_of(token),
                    scope.org_id,
                    scope.user_id,
                    as_text(created_at),
                    as_text(expires_at),
                ),
            )

    def add_for_member(
        self,
        token: str,
        member: Member,
        password_hash: str,
        *,
        created_at: datetime,
        expires_at: datetime,
    ) -> bool:
        """A session for a member, if ``password_hash`` is still the one of the member. It was
        compared a moment ago, and the password can have changed since."""
        with self._database.write() as conn:
            conn.execute(
                "DELETE FROM browser_sessions WHERE expires_at <= ?", (as_text(created_at),)
            )
            added = conn.execute(
                "INSERT INTO browser_sessions (token_hash, org_id, user_id, created_at, "
                "expires_at, member_id) SELECT ?, org_id, user_id, ?, ?, id FROM members "
                "WHERE id = ? AND password_hash = ?",
                (
                    hash_of(token),
                    as_text(created_at),
                    as_text(expires_at),
                    member.id,
                    password_hash,
                ),
            ).rowcount
        return added == 1

    def find(self, token: str, *, at: datetime) -> tuple[Scope, datetime, Member | None] | None:
        """Whose session it is and when it ends, or ``None`` if there is none at ``at``.

        The member is read each time, so that a new role counts at once. A session of a member
        who was removed is none.
        """
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM browser_sessions WHERE token_hash = ? AND expires_at > ?",
                (hash_of(token), as_text(at)),
            ).fetchone()
            if row is None:
                return None
            expires_at = datetime.fromisoformat(row["expires_at"])
            if row["member_id"] is None:
                return Scope(org_id=row["org_id"], user_id=row["user_id"]), expires_at, None
            found = conn.execute(
                "SELECT * FROM members WHERE id = ?", (row["member_id"],)
            ).fetchone()
        if found is None:
            return None
        member = member_of(found)
        return member.scope, expires_at, member

    def open_sessions(
        self, scope: Scope, *, at: datetime, token: str | None, member_id: str | None
    ) -> list[StoredSession]:
        """The open sessions of a member or, without ``member_id``, of the others who use
        ``scope``. Newest first. ``token`` marks the one of the caller."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT created_at, expires_at, token_hash = ? AS current FROM browser_sessions "
                "WHERE org_id = ? AND user_id = ? AND member_id IS ? AND expires_at > ? "
                "ORDER BY created_at DESC, rowid DESC",
                (hash_of(token or ""), scope.org_id, scope.user_id, member_id, as_text(at)),
            ).fetchall()
        return [
            StoredSession(
                started_at=datetime.fromisoformat(row["created_at"]),
                expires_at=datetime.fromisoformat(row["expires_at"]),
                current=bool(row["current"]),
            )
            for row in rows
        ]

    def delete_all(self, scope: Scope, member_id: str | None) -> int:
        """End what :meth:`open_sessions` lists. Returns how many there were."""
        with self._database.write() as conn:
            return conn.execute(
                "DELETE FROM browser_sessions WHERE org_id = ? AND user_id = ? AND member_id IS ?",
                (scope.org_id, scope.user_id, member_id),
            ).rowcount

    def delete(self, token: str) -> None:
        with self._database.write() as conn:
            conn.execute("DELETE FROM browser_sessions WHERE token_hash = ?", (hash_of(token),))
