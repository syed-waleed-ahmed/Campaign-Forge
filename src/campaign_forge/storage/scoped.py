"""Checks that the stores share: is this row there, and does it belong to the caller?"""

from __future__ import annotations

import sqlite3

from ..domain.scope import Scope
from ..exceptions import NotFoundError


def owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id


def check_campaign(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> None:
    """
    Raises:
        NotFoundError: if the caller has no such campaign.
    """
    found = conn.execute(
        "SELECT 1 FROM campaigns WHERE id = ? AND org_id = ? AND user_id = ?",
        (campaign_id, *owner(scope)),
    ).fetchone()
    if found is None:
        raise NotFoundError(f"Campaign {campaign_id!r} not found.")


def touch(conn: sqlite3.Connection, scope: Scope, campaign_id: str, moment: str) -> None:
    """Note that the campaign changed, for the order of the campaign table."""
    conn.execute(
        "UPDATE campaigns SET updated_at = ? WHERE id = ? AND org_id = ? AND user_id = ?",
        (moment, campaign_id, *owner(scope)),
    )


def newest_number(conn: sqlite3.Connection, scope: Scope, campaign_id: str, item_id: str) -> int:
    """The number of the newest version of a text.

    Raises:
        NotFoundError: if the caller has no such text in this campaign.
    """
    (number,) = conn.execute(
        "SELECT max(v.number) FROM content_items AS i JOIN content_versions AS v "
        "ON v.item_id = i.id AND v.org_id = i.org_id AND v.user_id = i.user_id "
        "WHERE i.id = ? AND i.campaign_id = ? AND i.org_id = ? AND i.user_id = ?",
        (item_id, campaign_id, *owner(scope)),
    ).fetchone()
    if number is None:
        raise NotFoundError(f"Content {item_id!r} not found.")
    return int(number)
