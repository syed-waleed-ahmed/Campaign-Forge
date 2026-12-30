"""Buffer, which plans posts for social networks (ADR-070): https://developers.buffer.com.

One address takes every request as GraphQL. It answers HTTP 200 also for most errors, so the
body says what happened. A post is made as a draft or for a fixed time, and never at once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
_POST = """query Post($input: PostInput!) {
  post(input: $input) {
    id status dueAt sentAt externalLink metricsUpdatedAt
    metrics { type name value unit }
  }
}"""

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
    value: float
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
    #: What the network counted. ``None`` before it is published, and for networks without
    #: numbers. Buffer itself gives a draft every number with the value 0, as a real account
    #: showed on 2026-12-30: :meth:`BufferClient.post` leaves those out, because nobody
    #: counted them.
    metrics: tuple[BufferMetric, ...] | None = None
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


class BufferClient:
    """
    Raises:
        ConfigurationError: if ``key`` cannot be a key.
    """

    def __init__(self, key: str, service: Service = BUFFER) -> None:
        self._service = service.with_key(key)
        self._headers = {"Authorization": f"Bearer {self._service.key}"}

    def channels(self) -> tuple[BufferChannel, ...]:
        """Every channel of every organization that the key may use.

        Raises:
            ServiceError: if Buffer does not say.
        """
        account = _dict(self._ask("account", _ORGANIZATIONS))
        found: list[BufferChannel] = []
        for organization in _list(account.get("organizations")):
            values = {"input": {"organizationId": _dict(organization).get("id")}}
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
        """A post with its state and its numbers.

        Raises:
            ServiceError: if Buffer does not say, or no longer has it.
        """
        answer = self._ask("post", _POST, {"input": {"id": post_id}})
        if answer is None:
            raise RefusedError("Buffer does not have this post any more.")
        post = self._service.read(BufferPost, answer)
        # Only a post that is out has numbers. An unknown number must never read as zero.
        return post if post.status == "sent" else post.model_copy(update={"metrics": None})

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


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []
