"""Passwords: what is asked of a new one, and how it is stored (ADR-073).

scrypt from the standard library, with parameters that OWASP lists as equal to its first
choice (https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
They are stored with each hash, so that a later version can raise them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import unicodedata

from ..exceptions import CapacityError

#: OWASP and NIST SP 800-63B-4 ask for this if a password is the only factor.
MIN_PASSWORD = 15
MAX_PASSWORD = 200
#: "aaaaaaaaaaaaaaa" is long, and the first thing somebody tries.
MIN_DIFFERENT = 5

_NAME = "scrypt"
_BYTES = 32


def password_problem(password: str, *, email: str = "") -> str | None:
    """Why this cannot be a new password. ``None``: it can."""
    text = _normal(password)
    if len(text) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. Four or five words are easy to remember."
    if len(text) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    if len(set(text)) < MIN_DIFFERENT:
        return "It repeats the same few characters. Use more different ones."
    if email and text.casefold() == email.casefold():
        return "Do not use your email address."
    return None


class PasswordHasher:
    """Makes and compares hashes, two at a time.

    One takes 128 * n * r bytes (32 MiB), so a crowd must not fill the memory. A few callers
    wait for their turn, each in its own thread. The rest is refused, because the server needs
    its threads for the people who are signed in.

    Raises:
        CapacityError: from both methods, if too many are waiting already.
    """

    def __init__(
        self, *, n: int = 2**15, r: int = 8, p: int = 3, at_once: int = 2, waiting: int = 8
    ) -> None:
        self._n, self._r, self._p = n, r, p
        self._turns = threading.BoundedSemaphore(at_once)
        self._places = threading.BoundedSemaphore(at_once + waiting)
        # What an unknown person's password is compared with: the same work, and never equal.
        self._nobody = self._text(secrets.token_bytes(16), secrets.token_bytes(_BYTES))

    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        return self._text(salt, self._derive(password, salt, self._n, self._r, self._p))

    def verify(self, password: str, stored: str | None) -> bool:
        """Whether it is the password behind ``stored``. ``None``, for a person who does not
        exist or has no password yet, takes as long and is never right."""
        name, n, r, p, salt, expected = (stored or self._nobody).split("$")
        if name != _NAME:
            raise ValueError(f"unknown password hash {name!r}")
        found = self._derive(password, _bytes(salt), int(n), int(r), int(p))
        return hmac.compare_digest(found, _bytes(expected)) and stored is not None

    def _derive(self, password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
        if not self._places.acquire(blocking=False):
            raise CapacityError("Many people sign in at this moment. Try again in a minute.")
        try:
            with self._turns:
                return hashlib.scrypt(
                    _normal(password).encode("utf-8", "surrogatepass"),
                    salt=salt,
                    n=n,
                    r=r,
                    p=p,
                    # What OpenSSL needs for these values. Without it, it stops at 32 MiB.
                    maxmem=128 * r * (n + p + 2),
                    dklen=_BYTES,
                )
        finally:
            self._places.release()

    def _text(self, salt: bytes, derived: bytes) -> str:
        parts = (self._n, self._r, self._p, _ascii(salt), _ascii(derived))
        return "$".join([_NAME, *map(str, parts)])


def _normal(password: str) -> str:
    """The same letters from two keyboards can be different code points."""
    return unicodedata.normalize("NFKC", password)


def _ascii(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _bytes(value: str) -> bytes:
    return base64.b64decode(value)
