"""The people of a workspace, their roles, and what each role may do (ADR-073)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .scope import Scope

MAX_MEMBER_NAME = 80
#: The longest address that a mail server accepts.
MAX_EMAIL = 254


class Permission(str, Enum):
    """What an endpoint can ask for."""

    #: See everything in the workspace and download it, and manage one's own sign-in.
    READ = "read"
    #: Write, generate, import, archive: everything that the other values do not name.
    EDIT = "edit"
    #: Decide about a text: approve it, release a step that waits, set a campaign live.
    APPROVE = "approve"
    #: Hand an approved text to another program or service.
    SEND = "send"
    #: Delete a campaign for good.
    DELETE = "delete"
    #: Invite, remove, and change roles.
    MEMBERS = "members"


class Role(str, Enum):
    """Each role can do what the one before it can."""

    VIEWER = "viewer"
    EDITOR = "editor"
    APPROVER = "approver"
    OWNER = "owner"

    @property
    def permissions(self) -> frozenset[Permission]:
        granted: set[Permission] = set()
        for role, added in _ADDED.items():
            granted |= added
            if role is self:
                break
        return frozenset(granted)


_ADDED: dict[Role, set[Permission]] = {
    Role.VIEWER: {Permission.READ},
    Role.EDITOR: {Permission.EDIT},
    Role.APPROVER: {Permission.APPROVE, Permission.SEND},
    Role.OWNER: {Permission.DELETE, Permission.MEMBERS},
}


class Member(BaseModel):
    """A person of a workspace. The password is not here: only the store can compare it."""

    model_config = ConfigDict(frozen=True)

    id: str
    #: Whose data it is: the scope of the workspace, without a person.
    workspace: Scope
    name: str = Field(min_length=1, max_length=MAX_MEMBER_NAME)
    email: str = Field(max_length=MAX_EMAIL)
    role: Role
    #: Has chosen a password, so can sign in.
    joined: bool
    #: Until when the last link works, if it was not used.
    link_expires_at: datetime | None
    created_at: datetime

    @property
    def scope(self) -> Scope:
        """The workspace, with this member as the one who acts."""
        return self.workspace.model_copy(update={"person": self.name})


@dataclass(frozen=True)
class Access:
    """Who makes a request, on whose data, and what they may do."""

    user: Literal["local", "api_key", "member"]
    #: The workspace. Its ``person`` is the name of the member.
    scope: Scope
    permissions: frozenset[Permission]
    member: Member | None = None

    @classmethod
    def of_local(cls) -> Access:
        """Whoever starts the server on this computer can also open the file."""
        return cls("local", Scope.local(), frozenset(Permission))

    @classmethod
    def of_key(cls, scope: Scope) -> Access:
        """A key is for programs, and several people can know it. So it cannot make a member,
        who would still be there when the key is gone."""
        return cls("api_key", scope, frozenset(Permission) - {Permission.MEMBERS})

    @classmethod
    def of_member(cls, member: Member) -> Access:
        return cls("member", member.scope, member.role.permissions, member)

    @property
    def limited_as(self) -> str:
        """Whose requests are counted together."""
        return self.member.id if self.member else self.scope.user_id
