"""Tenant scope: every stored or retrieved record belongs to exactly one scope."""

from __future__ import annotations

import hashlib
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ScopeId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[\w.:-]+$"),
]


class Scope(BaseModel):
    """Identifies the organisation and user that own a run, artifact or memory record.

    Repositories require a scope on every call, so there is no code path that
    can read across tenants by accident.

    The data of one scope is a workspace, and several members can share it (ADR-073).
    ``person`` is then the name of the one who acts, for the log. It says nothing about whose
    data it is: two scopes that differ only in it are equal, and no stored run has it.
    """

    model_config = ConfigDict(frozen=True)

    org_id: ScopeId
    user_id: ScopeId
    person: str | None = Field(default=None, exclude=True)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Scope):
            return NotImplemented
        return (self.org_id, self.user_id) == (other.org_id, other.user_id)

    def __hash__(self) -> int:
        return hash((self.org_id, self.user_id))

    @classmethod
    def local(cls) -> Scope:
        """The single-user scope used by the CLI and local library use."""
        return cls(org_id="local", user_id="local")

    @classmethod
    def of_key(cls, key: str) -> Scope:
        """The tenant of an API key: always the same one, and it does not give the key away."""
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        return cls(org_id="api", user_id=f"key-{digest}")
