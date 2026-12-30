"""A Google service account: its key file, and the short tokens that Google gives for it.

https://developers.google.com/identity/protocols/oauth2/service-account
Only ``google-auth`` signs here. It is the optional extra ``google`` and is imported when it is
needed. The request itself goes through the client of the caller, so no proxy, address or
setting of that library takes part. Nothing from the key file is ever part of a message.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..exceptions import ConfigurationError, ResultSourceError

TOKEN_URL = "https://oauth2.googleapis.com/token"
_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
#: The most that Google allows.
_LIFETIME_S = 3600
#: A token is not used in its last minute: it could end on the way.
_MARGIN_S = 60
#: A key file has less than 3 KB.
_MAX_FILE_BYTES = 64 * 1024
_MAX_ANSWER_BYTES = 64 * 1024
#: For a whole answer. What the client of a request limits is only the wait for its next piece.
_DEADLINE_S = 20.0

#: Signs the claims of a request for a token.
Sign = Callable[[dict[str, object]], bytes]


@dataclass(frozen=True)
class ServiceAccount:
    """Who asks, and the key that proves it."""

    email: str = field(repr=False)
    sign: Sign = field(repr=False)


#: Gives the account, or raises ``ConfigurationError`` with what a person has to change.
ReadAccount = Callable[[], ServiceAccount]


def read_key_file(path: Path) -> ServiceAccount:
    """The account in the JSON file that the Google Cloud console made.

    Raises:
        ConfigurationError: with what is wrong. It names the setting, not the path or a value.
    """
    try:
        with path.expanduser().open("rb") as file:
            data = file.read(_MAX_FILE_BYTES + 1)
    except (OSError, RuntimeError, ValueError):  # no such file, no home folder, a bad name
        raise ConfigurationError(
            "The file in CF_GA4_KEY_FILE cannot be read. Is the path right?"
        ) from None
    try:
        info = json.loads(data) if len(data) <= _MAX_FILE_BYTES else None
    except ValueError:
        info = None
    if not isinstance(info, dict) or info.get("type") != "service_account":
        raise ConfigurationError(
            "The file in CF_GA4_KEY_FILE is not the JSON key of a service account."
        )
    try:
        from google.auth import crypt, jwt
    except ImportError:
        raise ConfigurationError(
            "The package google-auth is missing. Install it with: pip install google-auth"
        ) from None
    email = info.get("client_email")
    try:
        signer = crypt.RSASigner.from_service_account_info(info)
    except Exception:  # what a broken key raises depends on the library below
        signer = None
    if signer is None or not isinstance(email, str) or not email:
        raise ConfigurationError(
            "The key in the file in CF_GA4_KEY_FILE is damaged. Make a new key."
        )
    return ServiceAccount(email, lambda claims: bytes(jwt.encode(signer, claims)))


class TemporaryGoogleError(ResultSourceError):
    """Google gave no answer now. The next attempt may get one."""


class BodyTooLargeError(Exception):
    """An answer has more bytes than allowed."""


def read_body(response: httpx.Response, most: int) -> bytes:
    """The body of a streamed answer, so that it can neither fill the memory nor go on for ever.

    Raises:
        BodyTooLargeError: as soon as it is longer than ``most``.
        httpx.ReadTimeout: if it has no end after :data:`_DEADLINE_S`.
    """
    body, end = bytearray(), time.monotonic() + _DEADLINE_S
    for part in response.iter_bytes():
        body.extend(part)
        if len(body) > most:
            raise BodyTooLargeError
        if time.monotonic() > end:
            raise httpx.ReadTimeout("the answer does not end")
    return bytes(body)


class _Token(BaseModel):
    access_token: str = Field(min_length=1)
    expires_in: float = Field(gt=0, allow_inf_nan=False)


class _Refused(BaseModel):
    error: str = ""
    error_description: str = ""


class TokenSource:
    """Access tokens for one scope. Each is used until shortly before its end."""

    def __init__(
        self, read_account: ReadAccount, scope: str, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._read_account = read_account
        self._scope = scope
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._ends = 0.0

    def token(self, client: httpx.Client) -> str:
        """
        Raises:
            ConfigurationError: if the key file cannot be used.
            ResultSourceError: if Google gives no token. ``TemporaryGoogleError``: not now.
            BodyTooLargeError: if the answer cannot be one.
            httpx.HTTPError: if there is no answer.
        """
        with self._lock:
            if not self._token or self._clock() >= self._ends:
                self._token, self._ends = self._ask(client)
            return self._token

    def drop(self, token: str) -> None:
        """Forget a token that was refused, unless another request has a new one already."""
        with self._lock:
            if self._token == token:
                self._token = ""

    def _ask(self, client: httpx.Client) -> tuple[str, float]:
        account = self._read_account()
        now = int(self._clock())
        assertion = account.sign(
            {
                "iss": account.email,
                "scope": self._scope,
                "aud": TOKEN_URL,
                "iat": now,
                "exp": now + _LIFETIME_S,
            }
        )
        form = {"grant_type": _GRANT, "assertion": assertion.decode("ascii")}
        with client.stream("POST", TOKEN_URL, data=form) as response:
            body = read_body(response, _MAX_ANSWER_BYTES)
        if response.status_code >= 500 or response.status_code == 429:
            raise TemporaryGoogleError(
                f"Google's sign-in has a problem of its own (HTTP {response.status_code}). "
                "Try again later."
            )
        if response.status_code != 200:
            raise ResultSourceError(_why_refused(body))
        try:
            answer = _Token.model_validate_json(body)
        except ValidationError:
            raise ResultSourceError(_UNREADABLE) from None
        return answer.access_token, now + answer.expires_in - _MARGIN_S


_UNREADABLE = "Google answered the sign-in with something that cannot be read. Try again later."


def _why_refused(body: bytes) -> str:
    try:
        refused = _Refused.model_validate_json(body)
    except ValidationError:
        refused = _Refused()
    if refused.error == "invalid_grant" and "short-lived" in refused.error_description:
        return (
            "Google refused the sign-in because of the time. The clock of the server is wrong: "
            "set it, and try again."
        )
    if refused.error in ("invalid_grant", "invalid_client", "disabled_client"):
        return (
            "Google does not accept the key of the service account. It was deleted, has expired, "
            "or the account is disabled. Make a new key, and put its path into CF_GA4_KEY_FILE."
        )
    return "Google refused the sign-in of the service account."
