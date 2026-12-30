"""``campaign-forge members``: turn the data of one person into the workspace of a team.

The first owner is made here and nowhere else, by somebody who can use this computer. The
owner invites the others in the settings of the web app. The command prints links and never
asks for a password.
"""

from __future__ import annotations

import argparse
import contextlib
import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .config import Settings
from .domain.members import Member, Role
from .domain.scope import Scope
from .exceptions import ConfigurationError, NotFoundError
from .services.members import MemberLink, MemberService, normal_email
from .services.sessions import SessionService
from .storage import CampaignStore, Database, MemberStore, SessionStore

DEFAULT_ADDRESS = "http://127.0.0.1:8000"


def _address(value: str) -> str:
    """argparse type for ``--address``."""
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        raise argparse.ArgumentTypeError("expected an address such as https://forge.example.com")
    return value.rstrip("/")


def add_members_commands(subparsers: Any) -> None:
    members = subparsers.add_parser("members", help="Let a team work on your campaigns")
    commands = members.add_subparsers(dest="members_command", required=True)

    owner = commands.add_parser(
        "add-owner", help="Make an owner of the campaigns that are here, and print the first link"
    )
    owner.add_argument("name", help="Shown in the history, for example 'Ada Rossi'")
    owner.add_argument("email", help="To sign in with. No email is sent")
    owner.add_argument(
        "--key",
        type=int,
        metavar="N",
        help="Use the campaigns of the Nth key in CF_API_KEYS. 0: those of this computer",
    )
    link = commands.add_parser("link", help="Print a new link for a member who cannot sign in")
    link.add_argument("email")
    listing = commands.add_parser("list", help="Show every member on this server")

    for command, function in ((owner, _add_owner), (link, _link), (listing, _list)):
        if command is not listing:
            command.add_argument(
                "--address",
                type=_address,
                default=DEFAULT_ADDRESS,
                help=f"Where people open Campaign Forge. Default: {DEFAULT_ADDRESS}",
            )
        command.add_argument("--json", action="store_true", help="Emit JSON to stdout")
        command.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
        command.set_defaults(func=function, needs_settings=True)


@contextlib.contextmanager
def _open(settings: Settings) -> Iterator[tuple[MemberService, CampaignStore]]:
    database = Database(settings.memory_db, secrets=settings.secret_values())
    try:
        sessions = SessionService(SessionStore(database))
        yield MemberService(MemberStore(database), sessions), CampaignStore(database)
    finally:
        database.close()


def _workspaces(settings: Settings) -> list[Scope]:
    """Whose data can be here: this computer's (0), and that of each API key from 1 on."""
    keys = settings.api_key_values
    if not keys:
        return [Scope.local()]
    from .api.gate import scope_for  # needs the "api" extra, as every use of a key does

    return [Scope.local(), *(scope_for(key) for key in keys)]


def _name(number: int | None) -> str:
    if number is None:
        return "a key that is not in CF_API_KEYS"
    return f"key {number} of CF_API_KEYS" if number else "this computer"


def _choose(
    settings: Settings, members: MemberService, campaigns: CampaignStore, key: int | None
) -> int:
    """Which data the owner gets. If it is not clear, the user has to say it: an owner of the
    wrong data would sign in and find nothing."""
    scopes = _workspaces(settings)
    if key is not None:
        if not 0 <= key < len(scopes):
            raise ConfigurationError(
                f"There is no key {key}: CF_API_KEYS has {len(scopes) - 1} of them."
            )
        return key
    counts = [campaigns.count(scope) for scope in scopes]
    used = [n for n, scope in enumerate(scopes) if counts[n] or members.all(scope)]
    if len(used) < 2:
        return used[0] if used else 0
    found = "; ".join(f"--key {n}: {_name(n)}, {counts[n]} campaigns" for n in used)
    raise ConfigurationError(f"More than one set of campaigns is here. Say which: {found}.")


def _add_owner(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    with _open(settings) as (members, campaigns):
        number = _choose(settings, members, campaigns, args.key)
        scope = _workspaces(settings)[number]
        link = members.invite(scope, name=args.name, email=args.email, role=Role.OWNER)
        count = campaigns.count(scope)
    if not args.json:
        console.print(
            f"[bold]{escape(link.member.name)}[/bold] is an owner of the {count} campaigns of "
            f"{_name(number)}."
        )
    return _print(link, args, console)


def _link(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    email = normal_email(args.email)
    with _open(settings) as (members, _):
        member = next((m for m in members.everybody() if m.email == email), None)
        if member is None:
            raise NotFoundError(f"There is no member with the address {email}.")
        link = members.new_link(member.workspace, member.id)
    return _print(link, args, console)


def _print(link: MemberLink, args: argparse.Namespace, console: Console) -> int:
    address = f"{args.address}/join#token={link.token}"
    if args.json:
        member = _json(link.member)
        print(json.dumps({**member, "link": address, "expires_at": str(link.expires_at)}))
        return 0
    console.print("This link lets one person choose a password. It works once, for three days:\n")
    console.print(address, soft_wrap=True, markup=False, highlight=False)
    if args.address == DEFAULT_ADDRESS:
        console.print(
            "\nIt opens on this computer, while the server runs. If people use another address, "
            "name it with --address."
        )
    return 0


def _list(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    numbers = {scope: number for number, scope in enumerate(_workspaces(settings))}
    with _open(settings) as (members, _):
        found = [(numbers.get(m.workspace), m) for m in members.everybody()]
    if args.json:
        print(json.dumps([{**_json(member), "key": number} for number, member in found]))
        return 0
    if not found:
        console.print("There are no members. Make the first one with: members add-owner")
        return 0
    table = Table("Name", "Email", "Role", "State", "Campaigns of")
    for number, member in found:
        state = "can sign in" if member.joined else "invited"
        table.add_row(
            escape(member.name), escape(member.email), member.role.value, state, _name(number)
        )
    console.print(table)
    return 0


def _json(member: Member) -> dict[str, Any]:
    return member.model_dump(mode="json", include={"id", "name", "email", "role", "joined"})
