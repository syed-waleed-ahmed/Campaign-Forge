"""The conversation about a campaign, and what it proposed (ADR-062)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass

from pydantic import TypeAdapter

from ..domain.assistant import AssistantTurn, Proposal, StoredProposal, TurnState
from ..domain.refine import ProposalState
from ..domain.scope import Scope
from ..exceptions import ConflictError, NotFoundError
from .database import Database, now
from .scoped import check_campaign

_PROPOSAL: TypeAdapter[Proposal] = TypeAdapter(Proposal)


@dataclass(frozen=True)
class Answer:
    """What a finished run adds to its turn."""

    text: str
    summary: str
    proposals: tuple[Proposal, ...]
    refused: tuple[str, ...]
    unknown_numbers: tuple[str, ...]
    model: str | None
    simulated: bool


class AssistantStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ #
    # Turns
    # ------------------------------------------------------------------ #
    def ask(
        self, scope: Scope, campaign_id: str, *, question: str, about: str | None, run_id: str
    ) -> None:
        """Add a question that is being answered by ``run_id``.

        Raises:
            NotFoundError: if the campaign was deleted meanwhile.
            ConflictError: if another question of this campaign is being answered.
        """
        with self._database.write() as conn:
            check_campaign(conn, scope, campaign_id)
            self._check_free(conn, scope, campaign_id)
            (number,) = conn.execute(
                "SELECT coalesce(max(number), 0) + 1 FROM assistant_turns WHERE campaign_id = ? "
                "AND org_id = ? AND user_id = ?",
                (campaign_id, *_owner(scope)),
            ).fetchone()
            conn.execute(
                "INSERT INTO assistant_turns (id, org_id, user_id, campaign_id, number, run_id, "
                "question, about, state, answer, refused_json, unknown_json, summary, simulated, "
                "created_at, asked_by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', '[]', '[]', '', 0, ?, ?)",
                (
                    f"trn-{uuid.uuid4().hex[:12]}",
                    *_owner(scope),
                    campaign_id,
                    number,
                    run_id,
                    self._database.clean(question),
                    about,
                    TurnState.WORKING.value,
                    now(),
                    scope.person,
                ),
            )

    def ask_again(self, scope: Scope, turn: AssistantTurn, *, run_id: str) -> None:
        """Answer the question of ``turn`` once more, with ``run_id``.

        Raises:
            ConflictError: if a question of this campaign is being answered.
        """
        with self._database.write() as conn:
            self._check_free(conn, scope, turn.campaign_id)
            conn.execute(
                "UPDATE assistant_turns SET state = ?, run_id = ?, error = NULL, "
                "retry_after = NULL, answered_at = NULL "
                "WHERE id = ? AND org_id = ? AND user_id = ?",
                (TurnState.WORKING.value, run_id, turn.id, *_owner(scope)),
            )

    def withdraw(self, scope: Scope, run_id: str) -> None:
        """Take a question back whose run could not start."""
        with self._database.write(deletes=True) as conn:
            conn.execute(
                "DELETE FROM assistant_turns WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run_id, *_owner(scope)),
            )

    def answer(self, scope: Scope, run_id: str, answer: Answer) -> None:
        """Keep the answer, unless nobody waits for it any more."""
        clean = self._database.clean
        with self._database.write() as conn:
            row = conn.execute(
                "SELECT id, campaign_id FROM assistant_turns WHERE run_id = ? AND org_id = ? "
                "AND user_id = ? AND state = ?",
                (run_id, *_owner(scope), TurnState.WORKING.value),
            ).fetchone()
            if row is None:  # stopped, or the conversation was deleted
                return
            moment = now()
            conn.execute(
                "UPDATE assistant_turns SET state = ?, answer = ?, summary = ?, refused_json = ?, "
                "unknown_json = ?, model = ?, simulated = ?, answered_at = ? WHERE id = ?",
                (
                    TurnState.ANSWERED.value,
                    clean(answer.text),
                    clean(answer.summary),
                    json.dumps(clean(answer.refused)),
                    json.dumps(answer.unknown_numbers),
                    answer.model,
                    answer.simulated,
                    moment,
                    row["id"],
                ),
            )
            for position, proposal in enumerate(answer.proposals):
                conn.execute(
                    "INSERT INTO assistant_proposals (id, org_id, user_id, campaign_id, turn_id, "
                    "position, change_json, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        f"prp-{uuid.uuid4().hex[:12]}",
                        *_owner(scope),
                        row["campaign_id"],
                        row["id"],
                        position,
                        json.dumps(clean(proposal.model_dump(mode="json"))),
                        ProposalState.OPEN.value,
                        moment,
                    ),
                )

    def give_up(
        self,
        scope: Scope,
        run_id: str,
        state: TurnState,
        error: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        """End a question without an answer, unless it has one."""
        with self._database.write() as conn:
            conn.execute(
                "UPDATE assistant_turns SET state = ?, error = ?, retry_after = ?, "
                "answered_at = ? WHERE run_id = ? AND org_id = ? AND user_id = ? AND state = ?",
                (
                    state.value,
                    self._database.clean(error),
                    retry_after,
                    now(),
                    run_id,
                    *_owner(scope),
                    TurnState.WORKING.value,
                ),
            )

    def turns(
        self, scope: Scope, campaign_id: str, *, limit: int
    ) -> tuple[list[AssistantTurn], int]:
        """The last turns, oldest first, and how many there are before them."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM assistant_turns WHERE campaign_id = ? AND org_id = ? "
                "AND user_id = ? ORDER BY number DESC LIMIT ?",
                (campaign_id, *_owner(scope), limit),
            ).fetchall()
            (count,) = conn.execute(
                "SELECT count(*) FROM assistant_turns WHERE campaign_id = ? AND org_id = ? "
                "AND user_id = ?",
                (campaign_id, *_owner(scope)),
            ).fetchone()
        return [_turn(row) for row in reversed(rows)], int(count) - len(rows)

    def campaign_of(self, scope: Scope, run_id: str) -> str | None:
        """The campaign whose question ``run_id`` answers, if the question is still there."""
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT campaign_id FROM assistant_turns WHERE run_id = ? AND org_id = ? "
                "AND user_id = ?",
                (run_id, *_owner(scope)),
            ).fetchone()
        return None if row is None else str(row["campaign_id"])

    def clear(self, scope: Scope, campaign_id: str) -> None:
        """Delete the conversation about a campaign with all its proposals."""
        with self._database.write(deletes=True) as conn:
            for table in ("assistant_proposals", "assistant_turns"):
                conn.execute(
                    f"DELETE FROM {table} WHERE campaign_id = ? AND org_id = ? AND user_id = ?",
                    (campaign_id, *_owner(scope)),
                )

    @staticmethod
    def _check_free(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> None:
        working = conn.execute(
            "SELECT 1 FROM assistant_turns WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
            "AND state = ?",
            (campaign_id, *_owner(scope), TurnState.WORKING.value),
        ).fetchone()
        if working is not None:
            raise ConflictError("Your last message is still being answered. Wait, or stop it.")

    # ------------------------------------------------------------------ #
    # Proposals
    # ------------------------------------------------------------------ #
    def proposals(self, scope: Scope, campaign_id: str) -> list[StoredProposal]:
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM assistant_proposals WHERE campaign_id = ? AND org_id = ? "
                "AND user_id = ? ORDER BY created_at, position",
                (campaign_id, *_owner(scope)),
            ).fetchall()
        return [_proposal(row) for row in rows]

    def proposal(self, scope: Scope, campaign_id: str, proposal_id: str) -> StoredProposal:
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM assistant_proposals WHERE id = ? AND campaign_id = ? "
                "AND org_id = ? AND user_id = ?",
                (proposal_id, campaign_id, *_owner(scope)),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Proposal {proposal_id!r} not found.")
        return _proposal(row)

    def decide(self, scope: Scope, proposal_id: str, state: ProposalState) -> None:
        """Note what the user decided. Of two decisions at once, only the first counts.

        Raises:
            ConflictError: if it was decided before.
        """
        with self._database.write() as conn:
            changed = conn.execute(
                "UPDATE assistant_proposals SET state = ?, decided_at = ? "
                "WHERE id = ? AND org_id = ? AND user_id = ? AND state = ?",
                (state.value, now(), proposal_id, *_owner(scope), ProposalState.OPEN.value),
            ).rowcount
        if not changed:
            raise ConflictError("This proposal was applied or dismissed before.")

    def reopen(self, scope: Scope, proposal_id: str) -> None:
        """Take a decision back that could not be carried out."""
        with self._database.write() as conn:
            conn.execute(
                "UPDATE assistant_proposals SET state = ?, decided_at = NULL "
                "WHERE id = ? AND org_id = ? AND user_id = ?",
                (ProposalState.OPEN.value, proposal_id, *_owner(scope)),
            )


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id


def _turn(row: sqlite3.Row) -> AssistantTurn:
    return AssistantTurn(
        id=row["id"],
        campaign_id=row["campaign_id"],
        number=row["number"],
        run_id=row["run_id"],
        question=row["question"],
        asked_by=row["asked_by"],
        about=row["about"],
        state=TurnState(row["state"]),
        answer=row["answer"],
        error=row["error"],
        retry_after=row["retry_after"],
        refused=tuple(json.loads(row["refused_json"])),
        unknown_numbers=tuple(json.loads(row["unknown_json"])),
        summary=row["summary"],
        model=row["model"],
        simulated=bool(row["simulated"]),
        created_at=row["created_at"],
        answered_at=row["answered_at"],
    )


def _proposal(row: sqlite3.Row) -> StoredProposal:
    return StoredProposal(
        id=row["id"],
        campaign_id=row["campaign_id"],
        turn_id=row["turn_id"],
        change=_PROPOSAL.validate_json(row["change_json"]),
        state=ProposalState(row["state"]),
        created_at=row["created_at"],
    )
