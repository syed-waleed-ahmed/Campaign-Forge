"""Buffer, which plans posts for social networks (ADR-070): https://developers.buffer.com.

One address takes every request as GraphQL. It answers HTTP 200 also for most errors, so the
body says what happened. A post is made as a draft or for a fixed time, and never at once.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..exceptions import ServiceError
from .outgoing import InDoubtError, NotSentError, RefusedError, Service

KEY_SETTING = "CF_BUFFER_API_KEY"
BUFFER = Service(
    "Buffer",
    "https://api.buffer.com",
    KEY_SETTING,
    key_help=(
        "It may have expired, because every key has a last day. Make a new one in Buffer and "
        f"set it as {KEY_SETTING} on the server."
    ),
    allowed_help=(
        "The key needs the permissions account:read, posts:read, posts:write and insights:read."
    ),
)

_ORGANIZATIONS = "query Organizations { account { organizations { id name } } }"
_CHANNELS = """query Channels($input: ChannelsInput!) {
  channels(input: $input) {
    id name displayName service type timezone isDisconnected isLocked
  }
}"""
_CREATE_POST = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status dueAt externalLink } }
    ... on MutationError { message }
  }
}"""
#: What is read of each post.
_POST_FIELDS = """
    id status dueAt sentAt externalLink channelService notificationStatus metricsUpdatedAt
    metrics { type name value unit }
"""
#: "A query is capped at 30 aliases": https://developers.buffer.com/guides/efficient-api-usage.md
MAX_POSTS = 30
#: A post is not there for this key. Of any other kind, an error is about more than one post.
_NO_POST = frozenset({"NOT_FOUND", "FORBIDDEN"})

#: Kinds of errors after which there is certainly no post. Any other kind may have made one.
_NOT_MADE = frozenset(
    {"InvalidInputError", "LimitReachedError", "NotFoundError", "UnauthorizedError"}
)
#: What needs a type in its metadata, also for a usual post.
_TYPED = frozenset({"instagram", "facebook"})
_BY_HAND = frozenset({("instagram", "profile"), ("facebook", "group")})
_MAX_LINK_CHARS = 2_000


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True, extra="ignore")


class BufferChannel(_Model):
    """An account at a network that is connected to Buffer."""

    id: str = Field(min_length=1)
    name: str | None = None
    display_name: str | None = Field(default=None, alias="displayName")
    #: The network, such as ``linkedin``. X is ``twitter``.
    service: str
    #: ``page``, ``profile``, ``group`` and so on.
    type: str | None = None
    #: Such as ``Europe/Rome``.
    timezone: str | None = None
    is_disconnected: bool = Field(default=False, alias="isDisconnected")
    is_locked: bool = Field(default=False, alias="isLocked")

    @property
    def title(self) -> str:
        return self.display_name or self.name or self.id

    @property
    def by_hand(self) -> bool:
        """Buffer only reminds a person, who then publishes the post on a phone."""
        return (self.service, self.type) in _BY_HAND


class BufferMetric(_Model):
    #: ``clicks``, ``impressions``, ``likes`` and so on.
    type: str
    name: str = ""
    #: "Defaults to 0 when the network did not report the metric."
    value: float = Field(allow_inf_nan=False)
    #: ``count`` or ``percentage``.
    unit: str


class BufferPost(_Model):
    """A post as Buffer has it now."""

    id: str = Field(min_length=1)
    #: ``draft``, ``needs_approval``, ``scheduled``, ``sending``, ``sent`` or ``error``.
    status: str = ""
    due_at: datetime | None = Field(default=None, alias="dueAt")
    sent_at: datetime | None = Field(default=None, alias="sentAt")
    #: The post at the network, once it is published.
    external_link: str | None = Field(default=None, alias="externalLink")
    #: The network that it is for, such as ``linkedin``.
    service: str = Field(default="", alias="channelService")
    #: Where Buffer only reminds a person: ``notified``, and then ``markedAsPublished``.
    notification: str | None = Field(default=None, alias="notificationStatus")
    #: What the network counted. ``None`` before it is published, and for networks without
    #: numbers. Buffer itself gives a draft every number with the value 0, as a real account
    #: showed on 2026-12-30: :meth:`BufferClient.posts` leaves those out, because nobody
    #: counted them.
    metrics: tuple[BufferMetric, ...] | None = None
    #: "Null until the daily ingestion job has processed the post."
    metrics_updated_at: datetime | None = Field(default=None, alias="metricsUpdatedAt")

    @field_validator("external_link")
    @classmethod
    def _a_page_or_nothing(cls, link: str | None) -> str | None:
        """A page of the app shows it as a link, so only an address with https is one."""
        if not link or not link.startswith("https://") or len(link) > _MAX_LINK_CHARS:
            return None
        return link if link.isprintable() and " " not in link else None


@dataclass(frozen=True)
class NewPost:
    channel: BufferChannel
    text: str
    #: When Buffer publishes it. ``None``: it is a draft, and a person decides in Buffer.
    due_at: datetime | None = None


class MissingPostsError(RefusedError):
    """Some of the posts are not there. One is enough, and Buffer gives none of the others.

    Attributes:
        gone: The ids of those that Buffer does not have. It may not name all of them.
        hidden: The same for those that it does not show to this key.
    """

    def __init__(self, gone: Collection[str], hidden: Collection[str], *, said: str) -> None:
        self.gone, self.hidden = frozenset(gone), frozenset(hidden)
        super().__init__("Buffer does not have this post any more.", said=said)


class BufferClient:
    """
    Raises:
        ConfigurationError: if ``key`` cannot be a key.
    """

    def __init__(self, key: str, service: Service = BUFFER) -> None:
        self._service = service.with_key(key)
        self._headers = {"Authorization": f"Bearer {self._service.key}"}

    def hiding_addresses(self) -> BufferClient:
        """This client for answers that are stored: see :meth:`Service.hiding_addresses`."""
        return BufferClient(self._service.key, self._service.hiding_addresses())

    def channels(self, before: Callable[[], None] = lambda: None) -> tuple[BufferChannel, ...]:
        """Every channel of every organization that the key may use. That takes a request for
        the organizations and one for each of them; ``before`` is called before every one.

        Raises:
            ServiceError: if Buffer does not say.
        """
        before()
        account = _dict(self._ask("account", _ORGANIZATIONS))
        found: list[BufferChannel] = []
        for organization in _list(account.get("organizations")):
            values = {"input": {"organizationId": _dict(organization).get("id")}}
            before()
            for channel in _list(self._ask("channels", _CHANNELS, values)):
                found.append(self._service.read(BufferChannel, channel))
        return tuple(found)

    def create_post(self, post: NewPost) -> BufferPost:
        """Make a draft, or a post that Buffer publishes at ``due_at``. Never call it twice for
        one post unless the first time raised ``NotSentError``.

        Raises:
            NotSentError, RefusedError, InDoubtError: see there.
        """
        channel = post.channel
        values: dict[str, Any] = {
            "channelId": channel.id,
            "text": post.text,
            "schedulingType": "notification" if channel.by_hand else "automatic",
        }
        if post.due_at is None:
            # The mode has to be there. A draft is not in the queue until a person puts it in.
            values |= {"mode": "addToQueue", "saveToDraft": True}
        else:
            moment = post.due_at.astimezone(timezone.utc)
            due = moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
            values |= {"mode": "customScheduled", "dueAt": due}
        if channel.service in _TYPED:
            kind: dict[str, Any] = {"type": "post"}
            if channel.service == "instagram":
                kind["shouldShareToFeed"] = True
            values["metadata"] = {channel.service: kind}
        answer = _dict(self._ask("createPost", _CREATE_POST, {"input": values}))
        outcome = answer.get("__typename")
        if outcome == "PostActionSuccess":
            return self._service.read(BufferPost, answer.get("post"))
        words = self._service.says(answer)
        if outcome in _NOT_MADE:
            raise RefusedError("Buffer refused it.", said=words)
        raise InDoubtError("Buffer reported an error.", said=words)

    def post(self, post_id: str) -> BufferPost:
        """A post with its state and its numbers. See :meth:`posts`."""
        return self.posts([post_id])[post_id]

    def posts(self, post_ids: Sequence[str]) -> dict[str, BufferPost]:
        """At most :data:`MAX_POSTS` posts with their state and their numbers, by their id. They
        take one request.

        Raises:
            MissingPostsError: if Buffer does not have all of them.
            ServiceError: if Buffer does not say. An answer of which a part failed is none: what
                failed would look like a number that nobody counted.
        """
        if len(post_ids) > MAX_POSTS:
            raise ValueError(f"Buffer takes {MAX_POSTS} posts in one request")
        if not post_ids:
            return {}
        asked = {f"p{number}": post_id for number, post_id in enumerate(post_ids)}
        body = {
            "query": _posts_document(asked),
            "variables": {name: {"id": post_id} for name, post_id in asked.items()},
        }
        reply = self._service.request("POST", headers=self._headers, body=body)
        answer = _dict(reply.data)
        if errors := _list(answer.get("errors")):
            raise self._no_posts(errors, asked, reply.status)
        found = _dict(answer.get("data"))
        posts = {}
        for name, post_id in asked.items():
            post = self._service.read(BufferPost, found.get(name))
            if post.id != post_id:
                raise self._service.unreadable()
            # Only a post that is out has numbers. An unknown number must never read as zero.
            sent = post.status == "sent"
            posts[post_id] = post if sent else post.model_copy(update={"metrics": None})
        return posts

    def _no_posts(
        self, errors: Sequence[Any], asked: Mapping[str, str], status: int
    ) -> ServiceError:
        """What the errors beside an answer about posts say. That a post is missing is only
        clear if the error names the place of the whole post, and is the only kind there."""
        missing: dict[str, set[str]] = {code: set() for code in _NO_POST}
        for error in map(_dict, errors):
            details, path = _dict(error.get("extensions")), _list(error.get("path"))
            code = details.get("code")
            name = path[0] if len(path) == 1 and isinstance(path[0], str) else ""
            if code not in _NO_POST or name not in asked:
                return self._error(details, self._service.says(error), status)
            missing[code].add(asked[name])
        words = self._service.says({"errors": errors})
        return MissingPostsError(missing["NOT_FOUND"], missing["FORBIDDEN"], said=words)

    def _ask(self, field: str, query: str, variables: Mapping[str, Any] | None = None) -> Any:
        """The value of the one field that ``query`` asks for."""
        body = {"query": query, "variables": dict(variables or {})}
        reply = self._service.request("POST", headers=self._headers, body=body)
        answer = _dict(reply.data)
        value = _dict(answer.get("data")).get(field)
        # A part of an answer can fail alone. What was made is made, whatever else is missing.
        if value is None and (errors := _list(answer.get("errors"))):
            details = _dict(_dict(errors[0]).get("extensions"))
            raise self._error(details, self._service.says(answer), reply.status)
        if value is None and not isinstance(answer.get("data"), dict):
            raise self._service.unreadable()
        return value

    def _error(
        self, details: Mapping[str, Any], words: str, status: int
    ) -> NotSentError | RefusedError | InDoubtError:
        code = details.get("code")
        if code == "RATE_LIMIT_EXCEEDED":
            pause = details.get("retryAfterSeconds")
            seconds = float(pause) if isinstance(pause, (int, float)) and pause > 0 else None
            return self._service.too_many(seconds, http_status=status, words=words)
        if code == "UNAUTHORIZED":
            return self._service.wrong_key(http_status=status, words=words)
        if code == "FORBIDDEN":
            return self._service.not_allowed(http_status=status, words=words)
        if code == "NOT_FOUND":
            return RefusedError("Buffer refused it.", http_status=status, said=words)
        return InDoubtError("Buffer reported an error.", http_status=status, said=words)


def _posts_document(names: Collection[str]) -> str:
    """One question about several posts, each under a name of its own."""
    given = ", ".join(f"${name}: PostInput!" for name in names)
    fields = "".join(f"  {name}: post(input: ${name}) {{{_POST_FIELDS}  }}\n" for name in names)
    return f"query Posts({given}) {{\n{fields}}}"


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []
