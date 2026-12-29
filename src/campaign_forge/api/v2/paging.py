"""The cursor of a list: where the page before ended, as text that a client only sends back."""

from __future__ import annotations

import base64
import binascii
import json

from ..errors import ApiError


def cursor_of(position: tuple[str, str]) -> str:
    return base64.urlsafe_b64encode(json.dumps(position).encode()).decode()


def position_of(cursor: str | None) -> tuple[str, str] | None:
    """The time and the id in a cursor.

    Raises:
        ApiError: 422 for a text that is no cursor.
    """
    if cursor is None:
        return None
    try:
        moment, item_id = json.loads(base64.urlsafe_b64decode(cursor))
    except (binascii.Error, ValueError, TypeError):
        raise ApiError(422, "invalid_request", "The cursor is not valid.") from None
    return str(moment), str(item_id)
