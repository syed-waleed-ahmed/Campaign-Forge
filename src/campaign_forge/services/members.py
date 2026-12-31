"""The people of a workspace: invite them, sign them in, change and remove them (ADR-073).

The app sends no email. An invitation and a forgotten password are the same thing: a link that
an owner passes on, and that lets one person choose a password once.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.members import MAX_EMAIL, MAX_MEMBER_NAME, Member, Role
from ..domain.scope import Scope
from ..exceptions import (
    ConfigurationError,
    NotFoundError,
    SignInError,
    TooManyAttemptsError,
    WeakPasswordError,
)
from ..logging_config import get_logger
from ..security.limits import SlidingWindowLimiter
from ..security.passwords import PasswordHasher, password_problem
from ..storage import MemberStore
from .sessions import BrowserSession, SessionService

LINK_LIFETIME = timedelta(days=3)
#: Passwords that can be tried for one address, whoever tries them and whether it exists. The
#: wait ends by itself, open sessions go on, and a new link works all the time.
ATTEMPTS = 10
ATTEMPTS_WINDOW = timedelta(minutes=15)

#: Nothing is sent there, so it only has to look like an address.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
_USED = (
    "This link was used, was replaced by a newer one, or has expired. Ask an owner for a new one."
)

_log = get_logger("members")


@dataclass(frozen=True)
class MemberLink:
    """A link for a member. The token is nowhere else, so it can be shown only now."""

    member: Member
    token: str
    expires_at: datetime


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MemberService:
    def __init__(
        self,
        store: MemberStore,
        sessions: SessionService,
        *,
        passwords: PasswordHasher | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._store = store
        self._sessions = sessions
        #: Tests put a quick one here.
        self.passwords = passwords or PasswordHasher()
        self._clock = clock
        self.attempts = SlidingWindowLimiter(ATTEMPTS, ATTEMPTS_WINDOW.total_seconds())

    # ------------------------------------------------------------------ #
    # For the owners
    # ------------------------------------------------------------------ #
    def all(self, scope: Scope) -> list[Member]:
        return self._store.all(scope)

    def everybody(self) -> list[Member]:
        """The members of every workspace, for whoever has this computer."""
        return self._store.everybody()

    def workspaces(self) -> frozenset[Scope]:
        """The data that the teams here work on."""
        return frozenset(member.workspace for member in self._store.everybody())

    def exist(self) -> bool:
        """Whether anyone can sign in with a password here."""
        return self._store.anybody_joined()

    def invite(self, scope: Scope, *, name: str, email: str, role: Role) -> MemberLink:
        """Add a member, who chooses a password with the link.

        Raises:
            ConfigurationError: if the name or the address cannot be used.
            ConflictError: if one of them is taken, or the first member is not an owner.
            CapacityError: if the workspace is full.
        """
        name, email = " ".join(name.split()), normal_email(email)
        if not name or len(name) > MAX_MEMBER_NAME or not name.isprintable():
            raise ConfigurationError(f"A name has 1 to {MAX_MEMBER_NAME} visible characters.")
        if not _EMAIL.fullmatch(email) or len(email) > MAX_EMAIL or not email.isprintable():
            raise ConfigurationError(f"{email[:80]!r} is not an email address.")
        token, expires_at = self._new_token()
        member = self._store.add(
            scope, name=name, email=email, role=role, token=token, expires_at=expires_at
        )
        _log.info("%s was invited as %s.", member.id, role.value)
        return MemberLink(member, token, expires_at)

    def new_link(self, scope: Scope, member_id: str) -> MemberLink:
        """A new link: for an invitation that has expired, or a password that was forgotten."""
        token, expires_at = self._new_token()
        member = self._store.set_link(scope, member_id, token=token, expires_at=expires_at)
        _log.info("%s got a new link.", member.id)
        return MemberLink(member, token, expires_at)

    def set_role(self, scope: Scope, member_id: str, role: Role) -> Member:
        """It counts from the next request of the member on. Raises ConflictError for the last
        owner who can sign in."""
        member = self._store.set_role(scope, member_id, role)
        _log.info("%s is now %s.", member.id, role.value)
        return member

    def remove(self, scope: Scope, member_id: str) -> None:
        """Sign a member out everywhere and forget the address and the password. Raises
        ConflictError for the last owner who can sign in."""
        self._store.remove(scope, member_id)
        _log.info("%s was removed.", member_id)

    # ------------------------------------------------------------------ #
    # For everybody
    # ------------------------------------------------------------------ #
    def of_link(self, token: str) -> Member:
        """Whom a link is for.

        Raises:
            NotFoundError: if it does not work, or not any more.
        """
        member = self._store.of_link(token, at=self._clock())
        if member is None:
            raise NotFoundError(_USED)
        return member

    def use_link(self, token: str, password: str) -> tuple[str, BrowserSession]:
        """Set the password of the member that the link is for, and sign in. Every other session
        of the member ends.

        Raises:
            NotFoundError: if the link does not work.
            WeakPasswordError: if the password is too easy to guess. The link still works then.
        """
        member = self.of_link(token)  # before the expensive part
        hashed = self._hashed(password, member)
        updated = self._store.use_link(token, hashed, at=self._clock())
        if updated is None:
            raise NotFoundError(_USED)
        _log.info("%s chose a password.", updated.id)
        return self._opened(updated, hashed)

    def sign_in(self, email: str, password: str) -> tuple[str, BrowserSession]:
        """
        Raises:
            TooManyAttemptsError: for an address with too many attempts, known or not.
            SignInError: if the address and the password do not belong together.
        """
        email = normal_email(email)
        self._count(email)
        found = self._store.with_password(email)
        right = self.passwords.verify(password, found[1] if found else None)
        if found is None or not right:
            raise SignInError("The email address or the password is not right.")
        return self._opened(*found)

    def change_password(
        self, member: Member, *, current: str, new: str
    ) -> tuple[str, BrowserSession]:
        """Every session of the member ends. The answer is a new one for this browser.

        Raises:
            TooManyAttemptsError: like :meth:`sign_in`, and with the same count.
            SignInError: if ``current`` is wrong.
            WeakPasswordError: if ``new`` is too easy to guess.
        """
        if problem := password_problem(new, email=member.email):
            raise WeakPasswordError(problem)
        self._count(member.email)
        found = self._store.with_password(member.email)
        right = self.passwords.verify(current, found[1] if found else None)
        if found is None or not right:
            raise SignInError("Your current password is not right.")
        hashed = self._hashed(new, member)
        updated = self._store.change_password(member.id, old_hash=found[1], new_hash=hashed)
        if updated is None:
            raise SignInError("Your password was changed meanwhile. Sign in again.")
        _log.info("%s changed the password.", member.id)
        return self._opened(updated, hashed)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _new_token(self) -> tuple[str, datetime]:
        return secrets.token_urlsafe(32), self._clock() + LINK_LIFETIME

    def _count(self, email: str) -> None:
        """Every attempt counts, the right one too, and before the password is compared: so
        attempts at the same time cannot be more, and nobody sees a difference."""
        wait = self.attempts.check(email)
        if wait is not None:
            raise TooManyAttemptsError(wait)

    def _hashed(self, password: str, member: Member) -> str:
        if problem := password_problem(password, email=member.email):
            raise WeakPasswordError(problem)
        return self.passwords.hash(password)

    def _opened(self, member: Member, password_hash: str) -> tuple[str, BrowserSession]:
        opened = self._sessions.open_for(member, password_hash)
        if opened is None:  # changed or removed since the password was compared
            raise SignInError("The email address or the password is not right.")
        return opened


def normal_email(email: str) -> str:
    """People write their own address in different ways."""
    return email.strip().casefold()


class Tenants:
    """Who has campaigns on this server: every API key and every team (ADR-073).

    A team and the key of the same campaigns are one of them. A team can begin while the server
    runs, so the answers are not kept.
    """

    def __init__(self, keys: Iterable[str], members: MemberService) -> None:
        self._keys = frozenset(Scope.of_key(key) for key in keys)
        self._members = members

    def _all(self) -> frozenset[Scope]:
        return self._keys | self._members.workspaces()

    def alone(self) -> bool:
        """Whether one of them has the server to itself. The user of this computer is not
        counted beside it, because a single key or team is theirs."""
        return len(self._all()) <= 1

    def shared(self) -> bool:
        """Whether there can be campaigns that the user of this computer, and the team of that
        user, do not know."""
        return bool(self._all() - {Scope.local()})
