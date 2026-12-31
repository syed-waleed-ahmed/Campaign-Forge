"""People for the tests of workspaces: members who can sign in, without waiting for scrypt."""

from __future__ import annotations

from campaign_forge.domain import Member, Role, Scope
from campaign_forge.security.passwords import PasswordHasher
from campaign_forge.services import Platform

PASSWORD = "four words that nobody guesses"
#: What the web app sends with every change.
WEB = {"X-CF-Client": "web"}


def quick(platform: Platform) -> Platform:
    """The real hash takes a tenth of a second and 32 MiB each time."""
    platform.members.passwords = PasswordHasher(n=16, r=1, p=1)
    return platform


def join(
    platform: Platform, name: str, role: Role = Role.OWNER, scope: Scope | None = None
) -> tuple[Member, str]:
    """Invite somebody and use the link. Returns the member and the token of the session."""
    email = f"{name.lower()}@example.com"
    link = platform.members.invite(scope or Scope.local(), name=name, email=email, role=role)
    token, session = platform.members.use_link(link.token, PASSWORD)
    assert session.member is not None
    return session.member, token


def as_member(token: str) -> dict[str, str]:
    """The headers of a browser that is signed in."""
    return {"Cookie": f"cf_session={token}", **WEB}
