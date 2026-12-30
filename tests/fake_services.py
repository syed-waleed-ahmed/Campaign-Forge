"""Buffer and Brevo on this computer, as their documents describe them (read on 2026-12-30).

They check what they get, keep what is made, and can be told to misbehave: see :class:`Trouble`.
A real account got one draft post and one draft email on 2026-12-30. Where it answered in
another way than its documents say, a note here says so.
"""

from __future__ import annotations

import itertools
import json
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from campaign_forge.services.connectors import Clients
from campaign_forge.tools.brevo import BREVO, BrevoClient
from campaign_forge.tools.buffer import BUFFER, BufferClient

#: All that this app may ever ask for: of Buffer the fields at the top of a document, of Brevo
#: the method and the path. Anything else is refused, and no test ends well after it. Posts are
#: read several at once, each under a name of its own: "p0 post p1 post".
MAY_ASK = re.compile(
    r"account|channels|p\d+ post(?: p\d+ post)*|mutation createPost"
    r"|GET /senders|GET /emailCampaigns/\d+|POST /emailCampaigns"
)
#: Of Buffer: "A query is capped at 30 aliases" (its guide "Efficient API Usage").
MOST_AT_ONCE = 30
#: What a real account gave for a draft on 2026-12-30: every number, with the value 0.
NOT_COUNTED = [
    {"type": kind, "name": name, "value": 0, "unit": unit}
    for kind, name, unit in (
        ("reactions", "Reactions", "count"),
        ("comments", "Comments", "count"),
        ("engagementRate", "Eng. Rate", "percentage"),
        ("reposts", "Reposts", "count"),
        ("impressions", "Impressions", "count"),
        ("clicks", "Clicks", "count"),
    )
]
#: The same of Brevo: a draft had each of its numbers, all of them 0, and no sent date.
NOTHING_SENT = ("sent", "delivered", "viewed", "uniqueViews", "clickers", "uniqueClicks")
BUFFER_KEY = "buffer-key-of-the-fake-server"
BREVO_KEY = "brevo-key-of-the-fake-server"

CHANNELS: dict[str, dict[str, Any]] = {
    "li": {"service": "linkedin", "type": "page", "name": "ecosip", "displayName": "EcoSip"},
    "ig": {"service": "instagram", "type": "business", "name": "ecosip.bottles"},
    "me": {"service": "instagram", "type": "profile", "name": "anna.sips"},
    "x": {"service": "twitter", "type": "profile", "name": "ecosip", "displayName": None},
    "fb": {"service": "facebook", "type": "page", "name": "EcoSip Bottles"},
    "group": {"service": "facebook", "type": "group", "name": "Cold water"},
}
SENDERS = [
    {"id": 7, "name": "EcoSip", "email": "hello@ecosip.example", "active": True, "ips": []},
    {"id": 8, "name": "Old", "email": "old@ecosip.example", "active": False, "ips": []},
]


@dataclass(frozen=True)
class Trouble:
    """What becomes of the next request that makes something, in the place of an answer."""

    status: int = 200
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    #: Do what was asked for, and wait this long with the answer.
    delay_s: float = 0.0
    #: Do what was asked for, and then close the connection.
    cut: bool = False


#: What Brevo answered on 2026-12-30 to a key from an address that it did not know.
NEW_ADDRESS = {
    "message": "We have detected you are using an unrecognised IP address 192.0.2.17. If you "
    "performed this action make sure to add the new IP address in this link: "
    "https://app.brevo.com/security/authorised_ips",
    "code": "unauthorized",
}


def asked_for(document: str) -> str:
    """What a document of GraphQL asks for: the fields at its top, after ``mutation`` if it is
    one. The name that a client gives its operation could say anything, so it does not count.
    """
    kind = re.match(r"\s*(\w+)", document)
    start = document.find("{")
    if kind is None or start < 0:
        return "nothing that can be read"
    fields, depth, brackets = [], 0, 0
    for token in re.findall(r"[{}()]|\.\.\.\s*on\s+\w+|[@$]?\w+", document[start:]):
        if token in ("{", "}"):
            depth += 1 if token == "{" else -1
        elif token in ("(", ")"):
            brackets += 1 if token == "(" else -1
        elif depth == 1 and not brackets:
            fields.append(token)
    return " ".join(([] if kind[1] == "query" else [kind[1]]) + fields)


def refused(code: str, message: str = "No.", **extensions: Any) -> dict[str, Any]:
    """How Buffer reports an error of the whole request."""
    return {"errors": [{"message": message, "extensions": {"code": code, **extensions}}]}


class FakeServices:
    def __init__(self, port: int = 0) -> None:
        self.channels = [
            {
                "id": name,
                "displayName": channel["name"],
                "timezone": "Europe/Rome",
                "isDisconnected": False,
                "isLocked": False,
                **channel,
            }
            for name, channel in CHANNELS.items()
        ]
        self.senders = list(SENDERS)
        self.keys = {"buffer": BUFFER_KEY, "brevo": BREVO_KEY}
        #: For the next requests that make something. For a question: ``asked_trouble``.
        self.trouble: list[Trouble] = []
        self.asked_trouble: list[Trouble] = []
        #: What was made, as it was asked for, with its id.
        self.posts: list[dict[str, Any]] = []
        self.emails: list[dict[str, Any]] = []
        #: No id is given twice, also if somebody deletes what had it.
        self._post_ids, self._email_ids = itertools.count(1), itertools.count(11)
        #: Posts that Buffer does not show to the key.
        self.hidden: set[str] = set()
        #: Every request: what its document asks of Buffer, or the method and the path of Brevo.
        self.asked: list[str] = []
        #: Called with each of them when it arrives, before anything is done.
        self.before: Callable[[str], None] | None = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                fake._answer(self)

            def do_GET(self) -> None:
                fake._answer(self)

            do_PUT = do_DELETE = do_PATCH = do_GET

            def log_message(self, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.02,))
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    # ------------------------------------------------------------------ #
    # What happens there without the app
    # ------------------------------------------------------------------ #
    def post_is_out(self, post_id: str, at: str, *, counted: bool = True, **numbers: int) -> None:
        """Buffer published a post, and its network counted this since then. Of a number that the
        network left out, Buffer gives a 0. Not ``counted``: Buffer has not asked it yet."""
        post = next(post for post in self.posts if post["id"] == post_id)
        post |= {"status": "sent", "sentAt": at, "metrics": None, "metricsUpdatedAt": None}
        if counted:
            post["metrics"] = [
                {**metric, "value": numbers.get(str(metric["type"]), 0)} for metric in NOT_COUNTED
            ]
            post["metricsUpdatedAt"] = _text(_now())

    def email_is_out(self, email_id: int, at: str, **numbers: int) -> None:
        """Somebody sent an email in Brevo, and Brevo counted this since then."""
        email = next(email for email in self.emails if email["id"] == email_id)
        email |= {"status": "sent", "sentDate": at}
        email["statistics"] = {"globalStats": {**dict.fromkeys(NOTHING_SENT, 0), **numbers}}

    # ------------------------------------------------------------------ #
    # The clients of the app, for this server
    # ------------------------------------------------------------------ #
    def buffer(self, key: str = BUFFER_KEY, **changes: Any) -> BufferClient:
        return BufferClient(key, self._here(BUFFER, "/buffer", changes))

    def brevo(self, key: str = BREVO_KEY, **changes: Any) -> BrevoClient:
        return BrevoClient(key, self._here(BREVO, "/brevo", changes))

    def clients(self) -> Clients:
        return Clients(self.buffer(), self.brevo())

    def _here(self, service: Any, path: str, changes: dict[str, Any]) -> Any:
        here = {
            "url": f"http://127.0.0.1:{self.port}{path}",
            "private_hosts": frozenset({"127.0.0.1"}),
        }
        return replace(service, **{**here, **changes})

    # ------------------------------------------------------------------ #
    # The server
    # ------------------------------------------------------------------ #
    def _answer(self, request: BaseHTTPRequestHandler) -> None:
        raw = request.rfile.read(int(request.headers.get("Content-Length") or 0))
        body = json.loads(raw) if raw else {}
        path = request.path.split("?")[0]
        if path == "/made":  # for the browser tests
            return _send(request, 200, {"posts": self.posts, "emails": self.emails})
        if path == "/trouble":
            self.trouble.append(Trouble(**body))
            return _send(request, 200, {})
        if path == "/post-is-out":
            self.post_is_out(**body)
            return _send(request, 200, {})
        if path == "/email-is-out":
            self.email_is_out(**body)
            return _send(request, 200, {})
        if path == "/delete-post":
            self.posts = [post for post in self.posts if post["id"] != body["post_id"]]
            return _send(request, 200, {})
        buffer = path == "/buffer"
        operation = (
            asked_for(str(body.get("query", "")))
            if buffer
            else f"{request.command} {path.removeprefix('/brevo')}"
        )
        self.asked.append(operation)
        if not MAY_ASK.fullmatch(operation):  # the tests in a browser have no other check
            no = "This app must not ask for that."
            answer = (
                refused("BAD_REQUEST", no) if buffer else {"code": "bad_request", "message": no}
            )
            return _send(request, 400, answer)
        if self.before is not None:
            self.before(operation)
        makes = operation in ("mutation createPost", "POST /emailCampaigns")
        waiting = self.trouble if makes else self.asked_trouble
        trouble = waiting.pop(0) if waiting else None
        if trouble and not (trouble.cut or trouble.delay_s):
            return _send(request, trouble.status, trouble.body, trouble.headers)
        given = request.headers["Authorization" if buffer else "api-key"]
        known = given == (f"Bearer {self.keys['buffer']}" if buffer else self.keys["brevo"])
        if buffer:
            status, answer = self._buffer(operation, body.get("variables", {}), known)
        else:
            status, answer = self._brevo(operation, body, known)
        if trouble and trouble.cut:
            request.close_connection = True
            return None
        if trouble:
            time.sleep(trouble.delay_s)
        return _send(request, status, answer)

    def _buffer(self, operation: str, variables: Any, known: bool) -> tuple[int, Any]:
        if not known:
            return 200, refused("UNAUTHORIZED", "Not authorized")
        given = variables.get("input", {})
        if operation == "account":
            return _data(account={"organizations": [{"id": "org", "name": "EcoSip"}]})
        if operation == "channels":
            return _data(channels=self.channels if given == {"organizationId": "org"} else [])
        if operation.endswith(" post"):
            return self._posts(operation.split()[::2], variables)
        if problem := self._invalid(given):
            return _data(createPost={"__typename": "InvalidInputError", "message": problem})
        made = {
            "id": f"post-{next(self._post_ids)}",
            "status": "draft" if given.get("saveToDraft") else "scheduled",
            "dueAt": given.get("dueAt"),
            "externalLink": None,
            "metrics": NOT_COUNTED,
            "asked": given,
        }
        self.posts.append(made)
        return _data(createPost={"__typename": "PostActionSuccess", "post": made})

    def _posts(self, names: list[str], variables: Any) -> tuple[int, Any]:
        """The field ``post`` cannot be empty, so one error empties the whole answer. That is what
        the specification of GraphQL says, and that the error names the field. The usual server
        stops at the first one, so only that is named."""
        if len(names) > MOST_AT_ONCE:
            return 200, {"errors": [{"message": "Query exceeds maximum allowed aliases."}]}
        there = {post["id"]: post for post in self.posts}
        found = {}
        for name in names:
            post_id = variables[name]["id"]
            if post_id in self.hidden:
                return 200, _no_post(name, "FORBIDDEN", "Not allowed")
            if post_id not in there:
                return 200, _no_post(name, "NOT_FOUND", "Post not found")
            channel = next(
                (c for c in self.channels if c["id"] == there[post_id]["asked"]["channelId"]), None
            )
            if channel is None:  # nobody has seen yet what Buffer says here
                return 200, _no_post(name, "NOT_FOUND", "Post not found")
            found[name] = {"channelService": channel["service"], **there[post_id]}
        return _data(**found)

    def _invalid(self, given: Any) -> str | None:
        channel = next((c for c in self.channels if c["id"] == given.get("channelId")), None)
        if channel is None:
            return "Channel not found"
        if given.get("schedulingType") not in ("automatic", "notification"):
            return "schedulingType is required"
        if given.get("mode") not in ("addToQueue", "customScheduled"):
            return "mode is required"  # and nothing in this app publishes at once
        service, metadata = channel["service"], given.get("metadata", {})
        if service in ("facebook", "instagram"):
            if metadata.get(service, {}).get("type") != "post":
                return f"{service.capitalize()} posts require a type"
            if service == "instagram" and "shouldShareToFeed" not in metadata[service]:
                return "shouldShareToFeed is required"
        elif metadata:
            return "metadata of another service"
        if given["mode"] == "customScheduled":
            if given.get("saveToDraft") or not given.get("dueAt", "").endswith("Z"):
                return "dueAt is required"
            if datetime.fromisoformat(given["dueAt"].replace("Z", "+00:00")) < _now():
                return "dueAt must be in the future"
            if service == "instagram":
                return "Instagram posts require at least one image or video."
        elif not given.get("saveToDraft"):
            return "a post in the queue is published without a person"
        return None

    def _brevo(self, operation: str, body: Any, known: bool) -> tuple[int, Any]:
        if not known:
            return 401, {"code": "unauthorized", "message": "Key not found"}
        if operation == "GET /senders":
            return 200, {"senders": self.senders}
        if operation.startswith("GET /emailCampaigns/"):
            for email in self.emails:
                if operation.endswith(f"/{email['id']}"):
                    return 200, email
            return 404, {"code": "document_not_found", "message": "Campaign ID does not exist"}
        sender = body.get("sender", {}).get("id")
        if not any(s["id"] == sender and s["active"] for s in self.senders):
            return 400, {"code": "invalid_parameter", "message": "Sender is invalid / inactive"}
        if not body.get("name") or not body.get("subject") or len(body["htmlContent"]) <= 10:
            return 400, {"code": "missing_parameter", "message": "Something is missing"}
        email = {
            "id": next(self._email_ids),
            "status": "draft",
            "createdAt": _text(_now()),
            "statistics": {"globalStats": dict.fromkeys(NOTHING_SENT, 0)},
            "asked": body,
        }
        self.emails.append(email)
        return 201, {"id": email["id"]}


def _no_post(name: str, code: str, message: str) -> dict[str, Any]:
    """How an answer about several posts fails because of one."""
    error = {"message": message, "path": [name], "extensions": {"code": code}}
    return {"data": None, "errors": [error]}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _text(moment: datetime) -> str:
    """As both services write a moment."""
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _data(**fields: Any) -> tuple[int, Any]:
    return 200, {"data": fields}


def _send(
    request: BaseHTTPRequestHandler, status: int, body: Any, headers: dict[str, str] | None = None
) -> None:
    raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
    try:
        request.send_response(status)
        for name, value in {
            "Content-Type": "application/json",
            "Content-Length": str(len(raw)),
            **(headers or {}),
        }.items():
            request.send_header(name, value)
        request.end_headers()
        request.wfile.write(raw)
    except OSError:
        pass  # the app no longer waits


@contextmanager
def fake_services(port: int = 0) -> Iterator[FakeServices]:
    fake = FakeServices(port)
    try:
        yield fake
    finally:
        fake.close()
    others = [operation for operation in fake.asked if not MAY_ASK.fullmatch(operation)]
    assert others == []
