"""The members of the workspaces: who they are, their role, and what signs them in (ADR-073).

A workspace is the data of one scope. Only this module reads or writes a password hash, and
the token of a link is here only as a hash, so a copy of the database signs nobody in.
"""

from __future__ import annotations

import hashlib
import sqlite3
import uuid
from datetime import datetime, timezone

from ..domain.members import Member, Role
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConflictError, NotFoundError
from .database import Database, now
from .scoped import owner

#: This is for a small team. The limit also keeps the page of the members one page.
MAX_MEMBERS = 50


class MemberStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ #
    # Reading
    # ------------------------------------------------------------------ #
    def all(self, scope: Scope) -> list[Member]:
        """The members of a workspace, the first one first."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM members WHERE org_id = ? AND user_id = ? ORDER BY created_at, rowid",
                owner(scope),
            ).fetchall()
        return [member_of(row) for row in rows]

    def everybody(self) -> list[Member]:
        """The members of every workspace, for whoever has this computer."""
        with self._database.read() as conn:
            rows = conn.execute("SELECT * FROM members ORDER BY created_at, rowid").fetchall()
        return [member_of(row) for row in rows]

    def anybody_joined(self) -> bool:
        """Whether anyone on this server can sign in with a password."""
        with self._database.read() as conn:
            found = conn.execute(
                "SELECT 1 FROM members WHERE password_hash IS NOT NULL LIMIT 1"
            ).fetchone()
        return found is not None

    def with_password(self, email: str) -> tuple[Member, str] | None:
        """The member with this address and the hash of the password, if there is one."""
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM members WHERE email = ? AND password_hash IS NOT NULL", (email,)
            ).fetchone()
        return None if row is None else (member_of(row), row["password_hash"])

    def of_link(self, token: str, *, at: datetime) -> Member | None:
        """Whom a link is for, if it still works."""
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM members WHERE link_hash = ? AND link_expires_at > ?",
                (hash_of(token), as_text(at)),
            ).fetchone()
        return None if row is None else member_of(row)

    # ------------------------------------------------------------------ #
    # Members
    # ------------------------------------------------------------------ #
    def add(
        self,
        scope: Scope,
        *,
        name: str,
        email: str,
        role: Role,
        token: str,
        expires_at: datetime,
    ) -> Member:
        """A new member with a link to choose a password.

        Raises:
            ConflictError: if the address or the name is taken, or if the workspace would begin
                with somebody who is not an owner.
            CapacityError: if the workspace is full.
        """
        with self._database.write() as conn:
            members = [
                member_of(row)
                for row in conn.execute(
                    "SELECT * FROM members WHERE org_id = ? AND user_id = ?", owner(scope)
                )
            ]
            if len(members) >= MAX_MEMBERS:
                raise CapacityError(f"The workspace has {MAX_MEMBERS} members, which is the limit.")
            if not members and role is not Role.OWNER:
                raise ConflictError("The first member of a workspace has to be an owner.")
            if any(member.name.casefold() == name.casefold() for member in members):
                # The log shows names, so two people must not have the same.
                raise ConflictError(f"There is a member with the name {name!r} already.")
            if conn.execute("SELECT 1 FROM members WHERE email = ?", (email,)).fetchone():
                raise ConflictError(f"{email} belongs to a member already.")
            member_id = f"mem-{uuid.uuid4().hex[:12]}"
            conn.execute(
                "INSERT INTO members (id, org_id, user_id, name, email, role, link_hash, "
                "link_expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    member_id,
                    *owner(scope),
                    name,
                    email,
                    role.value,
                    hash_of(token),
                    as_text(expires_at),
                    now(),
                ),
            )
            return member_of(_row(conn, scope, member_id))

    def set_role(self, scope: Scope, member_id: str, role: Role) -> Member:
        """
        Raises:
            NotFoundError: if the workspace has no such member.
            ConflictError: if it would have no owner then.
        """
        with self._database.write() as conn:
            if role is not Role.OWNER:
                _keep_an_owner(conn, scope, member_id)
            conn.execute(
                "UPDATE members SET role = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                (role.value, member_id, *owner(scope)),
            )
            return member_of(_row(conn, scope, member_id))

    def remove(self, scope: Scope, member_id: str) -> None:
        """Remove a member with the address, the password, the link and every session. The name
        stays where the log and the texts have it. Raises like :meth:`set_role`."""
        with self._database.write(deletes=True) as conn:
            _keep_an_owner(conn, scope, member_id)
            _end_sessions(conn, member_id)
            conn.execute(
                "DELETE FROM members WHERE id = ? AND org_id = ? AND user_id = ?",
                (member_id, *owner(scope)),
            )

    # ------------------------------------------------------------------ #
    # Links and passwords
    # ------------------------------------------------------------------ #
    def set_link(self, scope: Scope, member_id: str, *, token: str, expires_at: datetime) -> Member:
        """A new link for a member. The one before stops working; a password goes on until the
        link is used."""
        with self._database.write() as conn:
            conn.execute(
                "UPDATE members SET link_hash = ?, link_expires_at = ? "
                "WHERE id = ? AND org_id = ? AND user_id = ?",
                (hash_of(token), as_text(expires_at), member_id, *owner(scope)),
            )
            return member_of(_row(conn, scope, member_id))

    def use_link(self, token: str, password_hash: str, *, at: datetime) -> Member | None:
        """Set the password of the member that a link is for, once, and end every session of
        that member. ``None``: the link was used meanwhile, or does not work."""
        with self._database.write() as conn:
            row = conn.execute(
                "SELECT id FROM members WHERE link_hash = ? AND link_expires_at > ?",
                (hash_of(token), as_text(at)),
            ).fetchone()
            if row is None:
                return None
            return _set_password(conn, row["id"], password_hash)

    def change_password(self, member_id: str, *, old_hash: str, new_hash: str) -> Member | None:
        """Replace a password that was just compared, and end every session of the member.
        ``None``: it is another one by now, or the member was removed."""
        with self._database.write() as conn:
            same = conn.execute(
                "SELECT 1 FROM members WHERE id = ? AND password_hash = ?", (member_id, old_hash)
            ).fetchone()
            return None if same is None else _set_password(conn, member_id, new_hash)


def member_of(row: sqlite3.Row) -> Member:
    expires = row["link_expires_at"] if row["link_hash"] is not None else None
    return Member(
        id=row["id"],
        workspace=Scope(org_id=row["org_id"], user_id=row["user_id"]),
        name=row["name"],
        email=row["email"],
        role=Role(row["role"]),
        joined=row["password_hash"] is not None,
        link_expires_at=expires,
        created_at=row["created_at"],
    )


def hash_of(token: str) -> str:
    """A token is random and long, so a fast hash is enough for it."""
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def as_text(moment: datetime) -> str:
    # One format and one time zone, so that texts sort like the moments they stand for.
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _row(conn: sqlite3.Connection, scope: Scope, member_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM members WHERE id = ? AND org_id = ? AND user_id = ?",
        (member_id, *owner(scope)),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Member {member_id!r} not found.")
    return row


def _keep_an_owner(conn: sqlite3.Connection, scope: Scope, member_id: str) -> None:
    """Refuse to take the last owner who can sign in out of the workspace or of the role."""
    row = _row(conn, scope, member_id)
    if row["role"] != Role.OWNER.value or row["password_hash"] is None:
        return
    others = conn.execute(
        "SELECT 1 FROM members WHERE org_id = ? AND user_id = ? AND id <> ? AND role = ? "
        "AND password_hash IS NOT NULL",
        (*owner(scope), member_id, Role.OWNER.value),
    ).fetchone()
    if others is None:
        raise ConflictError(
            f"{row['name']} is the only owner who can sign in, and a workspace needs one. "
            "Make somebody else an owner first."
        )


def _set_password(conn: sqlite3.Connection, member_id: str, password_hash: str) -> Member:
    conn.execute(
        "UPDATE members SET password_hash = ?, link_hash = NULL, link_expires_at = NULL "
        "WHERE id = ?",
        (password_hash, member_id),
    )
    _end_sessions(conn, member_id)
    row: sqlite3.Row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
    return member_of(row)


def _end_sessions(conn: sqlite3.Connection, member_id: str) -> None:
    conn.execute("DELETE FROM browser_sessions WHERE member_id = ?", (member_id,))
