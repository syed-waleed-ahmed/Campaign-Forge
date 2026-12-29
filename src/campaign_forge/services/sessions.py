"""Signing a browser in: a session for a tenant, and one-time links for the local user."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.scope import Scope
from ..storage import SessionStore
from ..storage.sessions import StoredSession

SESSION_LIFETIME = timedelta(days=7)


@dataclass(frozen=True)
class BrowserSession:
    scope: Scope
    expires_at: datetime


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SessionService:
    """Sessions survive a restart. They end after a week, or when the user signs out."""

    def __init__(self, store: SessionStore, *, clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._clock = clock

    def open(self, scope: Scope) -> tuple[str, BrowserSession]:
        """A new session and its token. Only the browser keeps the token."""
        token = secrets.token_urlsafe(32)
        start = self._clock()
        session = BrowserSession(scope, start + SESSION_LIFETIME)
        self._store.add(token, scope, created_at=start, expires_at=session.expires_at)
        return token, session

    def find(self, token: str) -> BrowserSession | None:
        found = self._store.find(token, at=self._clock())
        return None if found is None else BrowserSession(*found)

    def close(self, token: str) -> None:
        self._store.delete(token)

    def open_sessions(self, scope: Scope, token: str | None = None) -> list[StoredSession]:
        """The open sessions of ``scope``, newest first; the one of ``token`` is ``current``."""
        return self._store.open_sessions(scope, at=self._clock(), token=token)

    def close_all(self, scope: Scope) -> int:
        """Sign out every browser of ``scope``. Returns how many sessions there were."""
        return self._store.delete_all(scope)


class LoginLinks:
    """Tokens that open one session each, for a server that runs on the user's own computer.

    They are in memory only: a restart makes new ones.
    """

    def __init__(self) -> None:
        self._scopes: dict[str, Scope] = {}
        self._lock = threading.Lock()

    def issue(self, scope: Scope) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._scopes[token] = scope
        return token

    def redeem(self, token: str) -> Scope | None:
        """The scope to sign in to, once. ``None`` for an unknown or used token."""
        with self._lock:
            return self._scopes.pop(token, None)
