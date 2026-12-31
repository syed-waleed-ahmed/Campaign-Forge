"""The members of a workspace: how they sign in, and how an owner manages them (ADR-073)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.members import MAX_EMAIL, MAX_MEMBER_NAME, Access, Member, Role
from ...domain.scope import Scope
from ...security.passwords import MIN_PASSWORD
from ...services import MemberLink, Platform
from ..errors import ApiError
from ..permissions import access_of
from .browser_session import session_info, set_session
from .models import SessionInfo

#: Longer than any password that is accepted, so that the answer can say what is wrong.
_ANY_PASSWORD = 1000


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignInOptions(BaseModel):
    password: bool = Field(description="Somebody can sign in here with a password.")
    min_password: int = Field(description="So many characters a new password has at least.")


class SignInRequest(_Request):
    email: str = Field(max_length=MAX_EMAIL)
    password: str = Field(max_length=_ANY_PASSWORD)


class LinkRequest(_Request):
    token: str = Field(max_length=200, description="What stands behind `#token=` in the link.")


class SignInLinkInfo(BaseModel):
    name: str
    email: str
    role: Role
    joined: bool = Field(description="True: the link is for a new password, not an invitation.")


class PasswordRequest(LinkRequest):
    password: str = Field(max_length=_ANY_PASSWORD, description="The new one.")


class PasswordChange(_Request):
    current: str = Field(max_length=_ANY_PASSWORD)
    new: str = Field(max_length=_ANY_PASSWORD)


class MemberInfo(BaseModel):
    id: str
    name: str
    email: str
    role: Role
    joined: bool = Field(description="Has chosen a password, so can sign in.")
    link_expires_at: datetime | None = Field(description="Until when an unused link works.")
    you: bool


class InviteRequest(_Request):
    name: str = Field(max_length=MAX_MEMBER_NAME, description="The history shows it.")
    email: str = Field(max_length=MAX_EMAIL, description="To sign in with. Nothing is sent there.")
    role: Role


class RoleRequest(_Request):
    role: Role


class MemberLinkInfo(BaseModel):
    member: MemberInfo
    token: str = Field(
        description="Put it behind `/join#token=` at the address of this server, and give the "
        "link to this person only. It is not shown again."
    )
    expires_at: datetime


def _info(member: Member, you: Member | None) -> MemberInfo:
    fields = member.model_dump(exclude={"workspace", "created_at"})
    return MemberInfo(you=you is not None and you.id == member.id, **fields)


def add_member_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    _add_sign_in(router, platform)
    _add_management(router, platform, caller)


def _add_sign_in(router: APIRouter, platform: Platform) -> None:
    members = platform.members

    def opened(request: Request, response: Response, token: str) -> SessionInfo:
        set_session(platform, request, response, token)
        session = platform.sessions.find(token)
        if session is None or session.member is None:  # removed at this moment
            raise ApiError(401, "unauthorized", "Sign in first, or send an API key.")
        access = Access.of_member(session.member)
        return session_info(platform, access, session.expires_at)

    @router.get("/sign-in", response_model=SignInOptions, tags=["session"])
    def get_sign_in_options() -> SignInOptions:
        """How somebody can sign in here. Needs no sign-in, like the other `/sign-in` paths."""
        return SignInOptions(password=members.exist(), min_password=MIN_PASSWORD)

    @router.post("/sign-in", response_model=SessionInfo, tags=["session"])
    def sign_in_with_password(
        body: SignInRequest, request: Request, response: Response
    ) -> SessionInfo:
        """Open a browser session for a member of a workspace. Needs the header `X-CF-Client`.

        403 `wrong_password` if the two do not belong together; it does not say if the address
        exists. 429 after 10 attempts for one address in 15 minutes.
        """
        token, _ = members.sign_in(body.email, body.password)
        return opened(request, response, token)

    @router.post("/sign-in/link", response_model=SignInLinkInfo, tags=["session"])
    def read_link(body: LinkRequest) -> SignInLinkInfo:
        """Whom an invitation or a link for a new password is for. It does not use the link."""
        member = members.of_link(body.token)
        fields = member.model_dump(include={"name", "email", "role", "joined"})
        return SignInLinkInfo(**fields)

    @router.post("/sign-in/link/password", response_model=SessionInfo, tags=["session"])
    def choose_password(body: PasswordRequest, request: Request, response: Response) -> SessionInfo:
        """Choose a password with a link, and sign in. The link works once.

        Every other session of this person ends.
        """
        token, _ = members.use_link(body.token, body.password)
        return opened(request, response, token)

    @router.put("/session/password", response_model=SessionInfo, tags=["session"])
    def change_password(body: PasswordChange, request: Request, response: Response) -> SessionInfo:
        """Change your own password. Every session of yours ends, and this browser gets a new
        one."""
        member = access_of(request).member
        if member is None:
            raise ApiError(409, "conflict", "Only a member of a workspace has a password.")
        token, _ = members.change_password(member, current=body.current, new=body.new)
        return opened(request, response, token)


def _add_management(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    members = platform.members
    path = "/members/{member_id}"

    def link_info(link: MemberLink, request: Request) -> MemberLinkInfo:
        return MemberLinkInfo(
            member=_info(link.member, access_of(request).member),
            token=link.token,
            expires_at=link.expires_at,
        )

    @router.get("/members", response_model=list[MemberInfo], tags=["members"])
    def list_members(request: Request, scope: Scope = Depends(caller)) -> list[MemberInfo]:
        """The members of your workspace, the first one first. For owners."""
        you = access_of(request).member
        return [_info(member, you) for member in members.all(scope)]

    @router.post(
        "/members",
        response_model=MemberLinkInfo,
        status_code=status.HTTP_201_CREATED,
        tags=["members"],
    )
    def invite(
        body: InviteRequest, request: Request, scope: Scope = Depends(caller)
    ) -> MemberLinkInfo:
        """Add a member. The answer has a link that works once and for three days. The app sends
        no email: pass it on yourself."""
        link = members.invite(scope, name=body.name, email=body.email, role=body.role)
        return link_info(link, request)

    @router.patch(path, response_model=MemberInfo, tags=["members"])
    def change_role(
        member_id: str, body: RoleRequest, request: Request, scope: Scope = Depends(caller)
    ) -> MemberInfo:
        """Give a member another role. It counts at once, also in pages that are open. 409 for
        the last owner who can sign in."""
        return _info(members.set_role(scope, member_id, body.role), access_of(request).member)

    @router.delete(path, status_code=status.HTTP_204_NO_CONTENT, tags=["members"])
    def remove(member_id: str, scope: Scope = Depends(caller)) -> None:
        """Remove a member, who is signed out at once. The history keeps the name. 409 for the
        last owner who can sign in."""
        members.remove(scope, member_id)

    @router.post(f"{path}/link", response_model=MemberLinkInfo, tags=["members"])
    def make_link(
        member_id: str, request: Request, scope: Scope = Depends(caller)
    ) -> MemberLinkInfo:
        """A new link for a member: the invitation has expired, or the password was forgotten.
        The link before stops working. The password works until the link is used."""
        return link_info(members.new_link(scope, member_id), request)
