"""What the versions of all campaigns say about the agents and the critic, and which
suggestions a person has answered (ADR-067)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from itertools import groupby

from ..domain.artifacts import Artifact
from ..domain.campaign import VersionOrigin
from ..domain.scope import Scope
from .database import Database, now
from .scoped import owner


@dataclass(frozen=True)
class CriticVerdict:
    """What the critic said of a text when it was written."""

    #: The critic and the version of its prompt. Another version is another judge.
    critic: str
    passed: bool


@dataclass(frozen=True)
class VersionNote:
    """A version without its text."""

    number: int
    origin: VersionOrigin
    restored_from: int | None
    simulated: bool
    approved: bool
    verdict: CriticVerdict | None
    #: The same for two texts that were written for the same input (ADR-051). ``None`` if it
    #: is not known.
    request_key: str | None


@dataclass(frozen=True)
class TextHistory:
    """A text of a campaign with all its versions, oldest first."""

    campaign_id: str
    item_id: str
    kind: str
    versions: tuple[VersionNote, ...]


class LearningStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def histories(
        self,
        scope: Scope,
        kinds: Collection[str],
        *,
        limit: int,
        campaigns: Collection[str] | None = None,
    ) -> list[TextHistory]:
        """The newest texts of these kinds, of all campaigns or of some."""
        chosen = "" if campaigns is None else f"AND campaign_id IN ({_marks(campaigns)}) "
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT i.campaign_id, i.kind, v.item_id, v.number, v.origin, v.restored_from, "
                "v.simulated, v.critic, v.critic_passed, v.request_key, "
                "a.number IS NOT NULL AS approved "
                "FROM (SELECT id, campaign_id, kind, created_at, rowid AS place FROM content_items "
                f"WHERE org_id = ? AND user_id = ? AND kind IN ({_marks(kinds)}) {chosen}"
                "ORDER BY created_at DESC, rowid DESC LIMIT ?) AS i "
                "JOIN content_versions AS v "
                "ON v.item_id = i.id AND v.org_id = ? AND v.user_id = ? "
                "LEFT JOIN approvals AS a ON a.item_id = v.item_id AND a.number = v.number "
                "AND a.org_id = v.org_id AND a.user_id = v.user_id "
                "ORDER BY i.created_at DESC, i.place DESC, v.number",
                (*owner(scope), *kinds, *(campaigns or ()), limit, *owner(scope)),
            ).fetchall()
        found = []
        for item_id, versions in groupby(rows, key=lambda row: row["item_id"]):
            notes = list(versions)
            found.append(
                TextHistory(
                    notes[0]["campaign_id"],
                    item_id,
                    notes[0]["kind"],
                    tuple(
                        VersionNote(
                            number=row["number"],
                            origin=VersionOrigin(row["origin"]),
                            restored_from=row["restored_from"],
                            simulated=bool(row["simulated"]),
                            approved=bool(row["approved"]),
                            verdict=CriticVerdict(row["critic"], bool(row["critic_passed"]))
                            if row["critic"] is not None
                            else None,
                            request_key=row["request_key"],
                        )
                        for row in notes
                    ),
                )
            )
        return found

    def artifacts(self, scope: Scope, item_id: str, numbers: Iterable[int]) -> dict[int, Artifact]:
        """The texts of some versions."""
        wanted = sorted(set(numbers))
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT number, artifact_json FROM content_versions WHERE item_id = ? "
                f"AND org_id = ? AND user_id = ? AND number IN ({_marks(wanted)})",
                (item_id, *owner(scope), *wanted),
            ).fetchall()
        return {row["number"]: Artifact.model_validate_json(row["artifact_json"]) for row in rows}

    # ------------------------------------------------------------------ #
    # Suggestions that a person has answered
    # ------------------------------------------------------------------ #
    def answered(self, scope: Scope, brand_id: str) -> frozenset[str]:
        """The hashes of the phrases that a person has accepted or rejected for this brand."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT phrase_hash FROM answered_suggestions "
                "WHERE org_id = ? AND user_id = ? AND brand_id = ?",
                (*owner(scope), brand_id),
            ).fetchall()
        return frozenset(row["phrase_hash"] for row in rows)

    def answer(self, scope: Scope, brand_id: str, phrase: Collection[str]) -> None:
        """Note that a person has decided about a phrase, so it is not suggested again."""
        with self._database.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO answered_suggestions "
                "(org_id, user_id, brand_id, phrase_hash, answered_at) VALUES (?, ?, ?, ?, ?)",
                (*owner(scope), brand_id, phrase_hash(phrase), now()),
            )

    def forget(self, scope: Scope, brand_id: str) -> None:
        """Delete the answers for a brand that is gone."""
        with self._database.write() as conn:
            conn.execute(
                "DELETE FROM answered_suggestions "
                "WHERE org_id = ? AND user_id = ? AND brand_id = ?",
                (*owner(scope), brand_id),
            )


def phrase_hash(phrase: Collection[str]) -> str:
    """Stored in place of the phrase, which comes from a private text."""
    return hashlib.sha256(json.dumps(list(phrase)).encode()).hexdigest()


def _marks(values: Collection[object]) -> str:
    return ", ".join("?" * len(values))
