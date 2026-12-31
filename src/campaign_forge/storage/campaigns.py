"""Campaigns, the runs that generate for them, and their content versions.

Every query filters on the scope, also where an id alone would find the row. Every string is
redacted before it is stored. A write that depends on what the caller read says so
(``revision`` or ``base``) and is refused with :class:`ConflictError` if that is out of date.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.artifacts import Artifact
from ..domain.campaign import (
    KEEP,
    AudienceUse,
    BriefDraft,
    Campaign,
    CampaignDates,
    CampaignRun,
    CampaignStatus,
    ContentItem,
    ContentVersion,
    Keep,
    VersionOrigin,
)
from ..domain.listing import CampaignQuery, Position
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConfigurationError, ConflictError, NotFoundError
from .activity import forget_run, log
from .audiences import check_audience
from .database import Database, now
from .facts import copy_facts
from .learning import CriticVerdict
from .listing import select_page
from .ownership import (
    campaign_runs_of,
    delete_campaign_rows,
    delete_tenant_rows,
)
from .performance import copy_landing_page
from .sources import copy_sources

MAX_CAMPAIGNS_PER_SCOPE = 1000
MAX_VERSIONS_PER_ITEM = 500
#: A run that is over, or that waits for a person.
_STOPPED = frozenset({"completed", "failed", "cancelled", "paused"})
_LOGGED_AS = {
    VersionOrigin.RESTORED: ActivityKind.TEXT_RESTORED,
    VersionOrigin.CORRECTED: ActivityKind.TEXT_CORRECTED,
    VersionOrigin.REFINED: ActivityKind.TEXT_REFINED,
    VersionOrigin.VARIATION: ActivityKind.TEXT_PICKED,
}


@dataclass(frozen=True)
class Output:
    """A finished output of a run, ready to become a version.

    A run can hold a text of an earlier run (ADR-051). That text is a version already.
    """

    name: str
    artifact: Artifact
    #: What the critic said, and the input it was written for (ADR-067).
    verdict: CriticVerdict | None = None
    request_key: str | None = None

    @property
    def simulated(self) -> bool:
        return is_simulated(self.artifact)


@dataclass(frozen=True)
class CampaignRow:
    """A line of the campaign table: the campaign, its last run and its content in numbers."""

    campaign: Campaign
    run: CampaignRun | None
    #: The name of each item, and what its newest version is right for: the settings it was
    #: written from, and the ones it was approved for.
    items: tuple[tuple[str, tuple[str, ...]], ...]
    #: The briefs of the campaign's runs and approvals, each by the digest of the settings
    #: that it was a part of.
    briefs: Mapping[str, BriefDraft]


@dataclass(frozen=True)
class CampaignPage:
    rows: list[CampaignRow]
    #: Where the next page starts, or ``None`` on the last one.
    next: Position | None


@dataclass(frozen=True)
class CampaignExtent:
    """How much belongs to a campaign."""

    texts: int
    versions: int
    runs: int
    #: Files with results.
    imports: int
    #: Questions to the assistant.
    messages: int


class CampaignStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ #
    # Campaigns
    # ------------------------------------------------------------------ #
    def create(
        self,
        scope: Scope,
        *,
        name: str,
        workflow: str,
        brief: BriefDraft,
        brand_id: str | None = None,
        audience: AudienceUse | None = None,
        skip_steps: Sequence[str] = (),
    ) -> Campaign:
        campaign_id = _new_campaign_id()
        with self._database.write() as conn:
            self._check_room(conn, scope)
            check_audience(conn, scope, audience, known=None)
            moment = now()
            conn.execute(
                "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
                "skip_steps_json, brand_id, audience_id, audience_revision, revision, created_at, "
                "updated_at, changed_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    campaign_id,
                    *_owner(scope),
                    self._database.clean(name),
                    workflow,
                    CampaignStatus.DRAFT.value,
                    self._json(brief),
                    json.dumps(list(skip_steps)),
                    brand_id,
                    audience.id if audience else None,
                    audience.revision if audience else None,
                    moment,
                    moment,
                    scope.person,
                ),
            )
            self._log(conn, scope, campaign_id, ActivityEntry(kind=ActivityKind.CREATED))
        return self.get(scope, campaign_id)

    def get(self, scope: Scope, campaign_id: str) -> Campaign:
        with self._database.read() as conn:
            return _campaign(self._campaign_row(conn, scope, campaign_id))

    def update(
        self,
        scope: Scope,
        campaign_id: str,
        *,
        revision: int,
        name: str,
        workflow: str,
        brief: BriefDraft,
        skip_steps: Sequence[str],
        brand_id: str | None | Keep = KEEP,
        audience: AudienceUse | None | Keep = KEEP,
        dates: CampaignDates | None = None,
    ) -> Campaign:
        """Replace what a person can change. Nothing is written if nothing differs.

        Without ``dates``, and with :data:`KEEP`, the campaign keeps what it has.

        Raises:
            ConflictError: if ``revision`` is not the current one.
        """
        values: dict[str, str | int | None] = {
            "name": self._database.clean(name),
            "workflow": workflow,
            "brief_json": self._json(brief),
            "skip_steps_json": json.dumps(list(skip_steps)),
        }
        if dates is not None:
            values["starts_on"] = dates.start.isoformat() if dates.start else None
            values["ends_on"] = dates.end.isoformat() if dates.end else None
        if not isinstance(brand_id, Keep):
            values["brand_id"] = brand_id
        if not isinstance(audience, Keep):
            values["audience_id"] = audience.id if audience else None
            values["audience_revision"] = audience.revision if audience else None
        with self._database.write() as conn:
            row = self._campaign_row(conn, scope, campaign_id)
            _check_revision(row, revision)
            if isinstance(audience, AudienceUse):
                check_audience(conn, scope, audience, known=_campaign(row).audience)
            if any(row[column] != value for column, value in values.items()):
                conn.execute(
                    f"UPDATE campaigns SET {', '.join(f'{column} = ?' for column in values)}, "
                    "revision = revision + 1, updated_at = ?, changed_by = ? "
                    "WHERE id = ? AND org_id = ? AND user_id = ?",
                    (*values.values(), now(), scope.person, campaign_id, *_owner(scope)),
                )
                before, row = _campaign(row), self._campaign_row(conn, scope, campaign_id)
                changed = _changed_fields(before, _campaign(row))
                entry = ActivityEntry(kind=ActivityKind.BRIEF_CHANGED, fields=changed)
                self._log(conn, scope, campaign_id, entry)
            return _campaign(row)

    def page(
        self,
        scope: Scope,
        query: CampaignQuery = CampaignQuery(),
        *,
        limit: int,
        after: Position | None = None,
    ) -> CampaignPage:
        """A page of the table. ``after`` is the ``next`` of the page before."""
        with self._database.read() as conn:
            rows, end = select_page(conn, scope, query, limit=limit, after=after)
            campaigns = [_campaign(row) for row in rows]
            runs = self._latest_runs(conn, scope, [c.id for c in campaigns])
            digests = self._latest_digests(conn, scope, [c.id for c in campaigns])
            briefs = self._briefs(conn, scope, [c.id for c in campaigns])
        result = [
            CampaignRow(c, runs.get(c.id), tuple(digests.get(c.id, ())), briefs.get(c.id, {}))
            for c in campaigns
        ]
        return CampaignPage(result, end)

    def names(self, scope: Scope) -> dict[str, str]:
        """The name of every campaign by its id, the oldest first. Archived ones too."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT id, name FROM campaigns WHERE org_id = ? AND user_id = ? "
                "ORDER BY created_at, id",
                _owner(scope),
            ).fetchall()
        return {row["id"]: row["name"] for row in rows}

    def brand_uses(self, scope: Scope) -> dict[str, int]:
        """How many campaigns use each brand, by its key. Archived ones count too."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT brand_id, count(*) AS uses FROM campaigns "
                "WHERE org_id = ? AND user_id = ? AND brand_id IS NOT NULL GROUP BY brand_id",
                _owner(scope),
            ).fetchall()
        return {row["brand_id"]: row["uses"] for row in rows}

    def of_brand(self, scope: Scope, brand_id: str) -> dict[str, Campaign]:
        """The campaigns that use a brand, by their id. Archived ones count too."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM campaigns WHERE org_id = ? AND user_id = ? AND brand_id = ?",
                (*_owner(scope), brand_id),
            ).fetchall()
        return {row["id"]: _campaign(row) for row in rows}

    # ------------------------------------------------------------------ #
    # Copying, archiving and deleting a campaign (ADR-054)
    # ------------------------------------------------------------------ #
    def duplicate(
        self,
        scope: Scope,
        campaign_id: str,
        *,
        name: str,
        texts: Mapping[str, str] | None = None,
    ) -> Campaign:
        """A new draft with the settings, the facts and the sources of a campaign and, with
        ``texts``, its newest texts. That is for each text, by its id, the digest of what it is
        right for.

        The copy shares no row with the campaign: every text starts again at version 1. What a
        person decided about the texts stays behind, and so do the results, the targets and the
        dates: a copy is mostly for another time.
        """
        copy_id = _new_campaign_id()
        with self._database.write() as conn:
            row = self._campaign_row(conn, scope, campaign_id)
            self._check_room(conn, scope)
            moment = now()
            fresh = {
                "id": copy_id,
                "name": self._database.clean(name),
                "status": CampaignStatus.DRAFT.value,
                "revision": 1,
                "created_at": moment,
                "updated_at": moment,
                "changed_by": scope.person,
                "archived_at": None,
                "starts_on": None,
                "ends_on": None,
            }
            # Every other column is a setting, also one that a later migration adds.
            values = {**dict(row), **fresh}
            conn.execute(
                f"INSERT INTO campaigns ({', '.join(values)}) VALUES ({_marks(tuple(values))})",
                tuple(values.values()),
            )
            copy_facts(conn, scope, campaign_id, copy_id)
            copy_sources(conn, scope, campaign_id, copy_id)
            copy_landing_page(conn, scope, campaign_id, copy_id)
            if texts is not None:
                self._copy_texts(conn, scope, campaign_id, copy_id, texts, source=row["name"])
            entry = ActivityEntry(kind=ActivityKind.CREATED, copy_of=row["name"])
            self._log(conn, scope, copy_id, entry)
        return self.get(scope, copy_id)

    def _copy_texts(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        copy_id: str,
        right_for: Mapping[str, str],
        *,
        source: str,
    ) -> None:
        items = conn.execute(
            "SELECT * FROM content_items WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
            "ORDER BY created_at, rowid",
            (campaign_id, *_owner(scope)),
        ).fetchall()
        for item in items:
            newest = self._newest(conn, scope, item["id"])
            # Without its id, so that the copy gets one of its own.
            artifact = Artifact.model_validate(newest.artifact.model_dump(exclude={"id"}))
            self._insert_version(
                conn,
                scope,
                self._item_for(conn, scope, copy_id, Output(item["name"], artifact)),
                artifact,
                origin=VersionOrigin.COPIED,
                brief_digest=right_for.get(item["id"], newest.brief_digest),
                simulated=newest.simulated,
                note=f"Copied from {source}, version {newest.number}",
            )

    def set_archived(self, scope: Scope, campaign_id: str, archived: bool) -> None:
        """Hide the campaign from the table, or show it again. Nothing else changes."""
        with self._database.write() as conn:
            row = self._campaign_row(conn, scope, campaign_id)
            if (row["archived_at"] is not None) != archived:
                moment = now()
                conn.execute(
                    "UPDATE campaigns SET archived_at = ?, updated_at = ? "
                    "WHERE id = ? AND org_id = ? AND user_id = ?",
                    (moment if archived else None, moment, campaign_id, *_owner(scope)),
                )
                kind = ActivityKind.ARCHIVED if archived else ActivityKind.UNARCHIVED
                self._log(conn, scope, campaign_id, ActivityEntry(kind=kind))

    def extent(self, scope: Scope, campaign_id: str) -> CampaignExtent:
        """How much a deletion of the campaign would remove."""
        with self._database.read() as conn:
            self._campaign_row(conn, scope, campaign_id)
            (texts, versions) = conn.execute(
                "SELECT count(DISTINCT item_id), count(*) FROM content_versions "
                "WHERE org_id = ? AND user_id = ? AND item_id IN "
                "(SELECT id FROM content_items WHERE campaign_id = ?)",
                (*_owner(scope), campaign_id),
            ).fetchone()
            imports, messages = (
                conn.execute(
                    f"SELECT count(*) FROM {table} "
                    "WHERE org_id = ? AND user_id = ? AND campaign_id = ?",
                    (*_owner(scope), campaign_id),
                ).fetchone()[0]
                for table in ("performance_imports", "assistant_turns")
            )
            runs = campaign_runs_of(conn, scope, campaign_id)
        return CampaignExtent(texts, versions, len(runs), imports, messages)

    def runs_of(self, scope: Scope, campaign_id: str) -> set[str]:
        """The id of every run that worked for the campaign."""
        with self._database.read() as conn:
            self._campaign_row(conn, scope, campaign_id)
            return campaign_runs_of(conn, scope, campaign_id)

    def delete(self, scope: Scope, campaign_id: str, *, runs: Collection[str]) -> None:
        """Delete the campaign and all that belongs to it. ``runs`` are its deleted runs.

        Raises:
            ConflictError: if another run has started since. Nothing is deleted then.
        """
        with self._database.write(deletes=True) as conn:
            self._campaign_row(conn, scope, campaign_id)
            if campaign_runs_of(conn, scope, campaign_id) - set(runs):
                raise ConflictError("A run started meanwhile, so the campaign was not deleted.")
            delete_campaign_rows(conn, scope, campaign_id)

    @staticmethod
    def _latest_digests(
        conn: sqlite3.Connection, scope: Scope, campaign_ids: Sequence[str]
    ) -> dict[str, list[tuple[str, tuple[str, ...]]]]:
        """For each campaign, its items by name with what the newest version is right for:
        the settings it was written from, and the ones it was approved for."""
        rows = conn.execute(
            "SELECT i.campaign_id, i.name, v.brief_digest, a.brief_digest AS approved_for, "
            "max(v.number) "
            "FROM content_items AS i JOIN content_versions AS v ON v.item_id = i.id "
            "LEFT JOIN approvals AS a ON a.item_id = v.item_id AND a.number = v.number "
            "AND a.org_id = v.org_id AND a.user_id = v.user_id "
            "WHERE i.org_id = ? AND i.user_id = ? AND v.org_id = ? AND v.user_id = ? "
            f"AND i.campaign_id IN ({_marks(campaign_ids)}) GROUP BY i.id",
            (*_owner(scope), *_owner(scope), *campaign_ids),
        ).fetchall()
        digests: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
        for row in rows:  # SQLite takes the other columns from the row with the max()
            right_for = tuple(d for d in (row["brief_digest"], row["approved_for"]) if d)
            digests.setdefault(row["campaign_id"], []).append((row["name"], right_for))
        return digests

    def briefs(self, scope: Scope, campaign_id: str) -> dict[str, BriefDraft]:
        """The briefs of the campaign's runs and approvals, each by the digest of the settings
        that it was a part of."""
        with self._database.read() as conn:
            return self._briefs(conn, scope, [campaign_id]).get(campaign_id, {})

    @staticmethod
    def _briefs(
        conn: sqlite3.Connection, scope: Scope, campaign_ids: Sequence[str]
    ) -> dict[str, dict[str, BriefDraft]]:
        rows = conn.execute(
            " UNION ".join(
                f"SELECT campaign_id, brief_digest, brief_json FROM {table} "
                "WHERE org_id = ? AND user_id = ? AND brief_json IS NOT NULL "
                f"AND campaign_id IN ({_marks(campaign_ids)})"
                for table in ("campaign_runs", "approvals")
            ),
            (*_owner(scope), *campaign_ids) * 2,
        ).fetchall()
        briefs: dict[str, dict[str, BriefDraft]] = {}
        for row in rows:
            brief = BriefDraft.model_validate_json(row["brief_json"])
            briefs.setdefault(row["campaign_id"], {})[row["brief_digest"]] = brief
        return briefs

    # ------------------------------------------------------------------ #
    # Runs
    # ------------------------------------------------------------------ #
    def link_run(
        self,
        scope: Scope,
        campaign_id: str,
        run_id: str,
        *,
        revision: int,
        status: str,
        brands: Mapping[str, str] | None = None,
        change_of: str | None = None,
    ) -> CampaignRun:
        """Record the run that is about to start, so its results are found after a crash.

        ``brands`` has the digest of the campaign's brand by its key, if it has one.
        ``change_of``: the run changes this text on request, and does not generate (ADR-061).

        Raises:
            ConflictError: if the campaign changed since ``revision``, or its last run is
                not over.
        """
        with self._database.write() as conn:
            row = self._campaign_row(conn, scope, campaign_id)
            _check_revision(row, revision)
            last = self._latest_runs(conn, scope, [campaign_id]).get(campaign_id)
            if last is not None and not last.settled:
                raise ConflictError("This campaign has a run that is not over yet.")
            conn.execute(
                "INSERT INTO campaign_runs (run_id, org_id, user_id, campaign_id, brief_digest, "
                "brief_json, status, settled, started_at, one_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    run_id,
                    *_owner(scope),
                    campaign_id,
                    _campaign(row).settings_digest(brands or {}),
                    row["brief_json"],
                    status,
                    now(),
                    int(change_of is not None),
                ),
            )
            conn.execute(
                "UPDATE campaigns SET updated_at = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                (now(), campaign_id, *_owner(scope)),
            )
            entry = ActivityEntry(kind=ActivityKind.RUN_STARTED, run_id=run_id, item_id=change_of)
            self._log(conn, scope, campaign_id, entry)
            return self._latest_runs(conn, scope, [campaign_id])[campaign_id]

    def unlink_run(self, scope: Scope, run_id: str) -> None:
        """Forget a run that could not start."""
        with self._database.write() as conn:
            conn.execute(
                "DELETE FROM campaign_runs WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run_id, *_owner(scope)),
            )
            forget_run(conn, scope, run_id)

    def set_status(
        self,
        scope: Scope,
        campaign_id: str,
        status: CampaignStatus,
        *,
        revision: int | None = None,
        entry: ActivityEntry | None = None,
    ) -> None:
        """Change the status. A person's change gives the ``revision`` it was decided on, and
        the campaign gets the next one. What the program does by itself gives none.

        Raises:
            ConflictError: if ``revision`` is not the current one.
        """
        entry = entry or ActivityEntry(kind=ActivityKind.STATUS_CHANGED, by="program")
        with self._database.write() as conn:
            row = self._campaign_row(conn, scope, campaign_id)
            if revision is not None:
                _check_revision(row, revision)
            decided = revision is not None
            conn.execute(
                "UPDATE campaigns SET status = ?, revision = revision + ?, updated_at = ?, "
                "changed_by = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                (
                    status.value,
                    int(decided),
                    now(),
                    scope.person if decided else row["changed_by"],
                    campaign_id,
                    *_owner(scope),
                ),
            )
            entry = entry.model_copy(update={"status": status.value})
            self._log(conn, scope, campaign_id, entry)

    def latest_run(self, scope: Scope, campaign_id: str) -> CampaignRun | None:
        with self._database.read() as conn:
            return self._latest_runs(conn, scope, [campaign_id]).get(campaign_id)

    def runs(
        self, scope: Scope, campaign_id: str, *, limit: int = -1, one_text: bool = True
    ) -> list[CampaignRun]:
        """The runs of a campaign, newest first. ``one_text=False``: only those that generated."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM campaign_runs WHERE org_id = ? AND user_id = ? "
                "AND campaign_id = ? AND one_text <= ? "
                "ORDER BY started_at DESC, rowid DESC LIMIT ?",
                (*_owner(scope), campaign_id, int(one_text), limit),
            ).fetchall()
        return [_run(row) for row in rows]

    def run(self, scope: Scope, run_id: str) -> CampaignRun | None:
        """The campaign's side of a run, or ``None`` if no campaign started it."""
        with self._database.read() as conn:
            row = conn.execute(
                "SELECT * FROM campaign_runs WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run_id, *_owner(scope)),
            ).fetchone()
        return None if row is None else _run(row)

    @staticmethod
    def _latest_runs(
        conn: sqlite3.Connection, scope: Scope, campaign_ids: Sequence[str]
    ) -> dict[str, CampaignRun]:
        rows = conn.execute(
            "SELECT * FROM campaign_runs WHERE org_id = ? AND user_id = ? "
            f"AND campaign_id IN ({_marks(campaign_ids)}) ORDER BY started_at, rowid",
            (*_owner(scope), *campaign_ids),
        ).fetchall()
        return {row["campaign_id"]: _run(row) for row in rows}  # the last one wins

    def adopt(
        self,
        scope: Scope,
        run: CampaignRun,
        outputs: Iterable[Output],
        *,
        status: str,
        settled: bool,
    ) -> CampaignRun:
        """Turn a run's finished outputs into versions, and note how far the run is.

        Repeating it changes nothing: an output that is a version already is skipped, also
        one that another run of the campaign made.
        """
        outputs = list(outputs)
        with self._database.read() as conn:
            known = self._adopted(conn, scope, run.campaign_id)
        new = [output for output in outputs if output.artifact.id not in known]
        if not new and (run.status, run.settled) == (status, settled):
            return run
        with self._database.write() as conn:
            self._campaign_row(conn, scope, run.campaign_id)
            # Another reader may have been first.
            known = self._adopted(conn, scope, run.campaign_id)
            for output in new:
                if output.artifact.id not in known:
                    item_id = self._item_for(conn, scope, run.campaign_id, output)
                    self._insert_version(
                        conn,
                        scope,
                        item_id,
                        output.artifact,
                        origin=VersionOrigin.GENERATED,
                        brief_digest=run.brief_digest,
                        run_id=run.run_id,
                        output_id=output.artifact.id,
                        simulated=output.simulated,
                        verdict=output.verdict,
                        request_key=output.request_key,
                    )
            (before,) = conn.execute(
                "SELECT status FROM campaign_runs WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (run.run_id, *_owner(scope)),
            ).fetchone()
            if status in _STOPPED and status != before:
                entry = ActivityEntry(
                    kind=ActivityKind.RUN_STOPPED, by="program", run_id=run.run_id, status=status
                )
                self._log(conn, scope, run.campaign_id, entry)
            conn.execute(
                "UPDATE campaign_runs SET status = ?, settled = ? "
                "WHERE run_id = ? AND org_id = ? AND user_id = ?",
                (status, int(settled), run.run_id, *_owner(scope)),
            )
            conn.execute(
                "UPDATE campaigns SET updated_at = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                (now(), run.campaign_id, *_owner(scope)),
            )
        return run.model_copy(update={"status": status, "settled": settled})

    @staticmethod
    def _adopted(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> set[str]:
        rows = conn.execute(
            "SELECT v.output_id FROM content_items AS i "
            "JOIN content_versions AS v ON v.item_id = i.id "
            "WHERE i.campaign_id = ? AND i.org_id = ? AND i.user_id = ? "
            "AND v.org_id = ? AND v.user_id = ? AND v.output_id IS NOT NULL",
            (campaign_id, *_owner(scope), *_owner(scope)),
        ).fetchall()
        return {row["output_id"] for row in rows}

    # ------------------------------------------------------------------ #
    # Content
    # ------------------------------------------------------------------ #
    def items(self, scope: Scope, campaign_id: str) -> list[tuple[ContentItem, ContentVersion]]:
        """The campaign's items in the order they were first written, each with its newest
        version."""
        with self._database.read() as conn:
            self._campaign_row(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM content_items WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
                "ORDER BY created_at, rowid",
                (campaign_id, *_owner(scope)),
            ).fetchall()
            return [(_item(row), self._newest(conn, scope, row["id"])) for row in rows]

    def item(self, scope: Scope, campaign_id: str, item_id: str) -> ContentItem:
        with self._database.read() as conn:
            return _item(self._item_row(conn, scope, campaign_id, item_id))

    def versions(self, scope: Scope, item: ContentItem) -> list[ContentVersion]:
        """Every version of the item, newest first."""
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM content_versions WHERE item_id = ? AND org_id = ? AND user_id = ? "
                "ORDER BY number DESC",
                (item.id, *_owner(scope)),
            ).fetchall()
        if not rows:  # an item has always a version, so somebody has just deleted it
            raise NotFoundError(f"Content {item.id!r} not found.")
        return [_version(row) for row in rows]

    def version(self, scope: Scope, item: ContentItem, number: int | None = None) -> ContentVersion:
        """One version of the item, or its newest."""
        with self._database.read() as conn:
            if number is None:
                return self._newest(conn, scope, item.id)
            row = conn.execute(
                "SELECT * FROM content_versions "
                "WHERE item_id = ? AND number = ? AND org_id = ? AND user_id = ?",
                (item.id, number, *_owner(scope)),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Version {number} not found.")
        return _version(row)

    def add_version(
        self,
        scope: Scope,
        item: ContentItem,
        artifact: Artifact,
        *,
        base: int,
        origin: VersionOrigin,
        source: ContentVersion,
        note: str = "",
        settings: str | None = None,
        run_id: str | None = None,
        output: Artifact | None = None,
        by: Literal["person", "program"] = "person",
    ) -> ContentVersion:
        """Append a version that a person made from ``source`` when ``base`` was the newest.

        It keeps what holds for the source: the brief it answers, and whether it is simulated.
        ``run_id`` is set if a run did it and not a person alone: it brought ``source`` back, or
        wrote ``output``. A run that brings a text back gives its own ``settings``, the digest
        of what it was started with: it took the text over because it is right for them. An
        output becomes a version only once, so repeating the call returns that version. ``by``
        is ``program`` if the version came at the end of a run.

        Raises:
            ConflictError: if ``base`` is not the newest version any more.
        """
        with self._database.write() as conn:
            self._item_row(conn, scope, item.campaign_id, item.id)
            if output is not None:
                known = conn.execute(
                    "SELECT * FROM content_versions "
                    "WHERE item_id = ? AND output_id = ? AND org_id = ? AND user_id = ?",
                    (item.id, output.id, *_owner(scope)),
                ).fetchone()
                if known is not None:
                    return _version(known)
            last = self._newest(conn, scope, item.id)
            newest = last.number
            if newest != base:
                raise stale_version(last, base)
            self._insert_version(
                conn,
                scope,
                item.id,
                artifact,
                origin=origin,
                brief_digest=settings or source.brief_digest,
                simulated=source.simulated or (output is not None and is_simulated(output)),
                run_id=run_id,
                output_id=output.id if output is not None else None,
                restored_from=source.number if origin is VersionOrigin.RESTORED else None,
                note=note,
                saved_by=scope.person if by == "person" else None,
            )
            conn.execute(
                "UPDATE campaigns SET updated_at = ? WHERE id = ? AND org_id = ? AND user_id = ?",
                (now(), item.campaign_id, *_owner(scope)),
            )
            entry = ActivityEntry(
                kind=_LOGGED_AS.get(origin, ActivityKind.TEXT_EDITED),
                by=by,
                run_id=run_id,
                item_id=item.id,
                version=newest + 1,
                note=note,
            )
            self._log(conn, scope, item.campaign_id, entry)
            return self._newest(conn, scope, item.id)

    def _item_for(
        self, conn: sqlite3.Connection, scope: Scope, campaign_id: str, output: Output
    ) -> str:
        """The item that this output fills, created the first time."""
        row = conn.execute(
            "SELECT id FROM content_items "
            "WHERE campaign_id = ? AND name = ? AND kind = ? AND org_id = ? AND user_id = ?",
            (campaign_id, output.name, output.artifact.kind, *_owner(scope)),
        ).fetchone()
        if row is not None:
            return str(row["id"])
        item_id = f"itm-{uuid.uuid4().hex[:12]}"
        conn.execute(
            "INSERT INTO content_items (id, org_id, user_id, campaign_id, name, kind, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item_id, *_owner(scope), campaign_id, output.name, output.artifact.kind, now()),
        )
        return item_id

    def _insert_version(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        item_id: str,
        artifact: Artifact,
        *,
        origin: VersionOrigin,
        brief_digest: str,
        simulated: bool,
        run_id: str | None = None,
        output_id: str | None = None,
        restored_from: int | None = None,
        note: str = "",
        verdict: CriticVerdict | None = None,
        request_key: str | None = None,
        saved_by: str | None = None,
    ) -> None:
        (last,) = conn.execute(
            "SELECT coalesce(max(number), 0) FROM content_versions "
            "WHERE item_id = ? AND org_id = ? AND user_id = ?",
            (item_id, *_owner(scope)),
        ).fetchone()
        if last >= MAX_VERSIONS_PER_ITEM:
            raise CapacityError(f"This text already has {last} versions, which is the limit.")
        conn.execute(
            "INSERT INTO content_versions (item_id, number, org_id, user_id, artifact_json, "
            "origin, brief_digest, run_id, output_id, simulated, restored_from, note, created_at, "
            "critic, critic_passed, request_key, saved_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                item_id,
                last + 1,
                *_owner(scope),
                self._json(artifact),
                origin.value,
                brief_digest,
                run_id,
                output_id,
                int(simulated),
                restored_from,
                self._database.clean(note),
                now(),
                verdict.critic if verdict else None,
                int(verdict.passed) if verdict else None,
                request_key,
                saved_by,
            ),
        )

    @staticmethod
    def _newest(conn: sqlite3.Connection, scope: Scope, item_id: str) -> ContentVersion:
        row = conn.execute(
            "SELECT * FROM content_versions WHERE item_id = ? AND org_id = ? AND user_id = ? "
            "ORDER BY number DESC LIMIT 1",
            (item_id, *_owner(scope)),
        ).fetchone()
        if row is None:  # deleted, as in :meth:`versions`
            raise NotFoundError(f"Content {item_id!r} not found.")
        return _version(row)

    # ------------------------------------------------------------------ #
    # Deletion
    # ------------------------------------------------------------------ #
    def count(self, scope: Scope) -> int:
        with self._database.read() as conn:
            (count,) = conn.execute(
                "SELECT count(*) FROM campaigns WHERE org_id = ? AND user_id = ?", _owner(scope)
            ).fetchone()
        return int(count)

    def delete_scope(self, scope: Scope) -> int:
        """Delete everything of ``scope`` in this database: campaigns, audiences, sessions and
        custom workflows. Returns how many campaigns it had."""
        with self._database.write(deletes=True) as conn:
            (count,) = conn.execute(
                "SELECT count(*) FROM campaigns WHERE org_id = ? AND user_id = ?", _owner(scope)
            ).fetchone()
            delete_tenant_rows(conn, scope)
        return int(count)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    @staticmethod
    def _check_room(conn: sqlite3.Connection, scope: Scope) -> None:
        (count,) = conn.execute(
            "SELECT count(*) FROM campaigns WHERE org_id = ? AND user_id = ?", _owner(scope)
        ).fetchone()
        if count >= MAX_CAMPAIGNS_PER_SCOPE:
            raise CapacityError(f"You already have {count} campaigns, which is the limit.")

    @staticmethod
    def _campaign_row(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = conn.execute(
            "SELECT * FROM campaigns WHERE id = ? AND org_id = ? AND user_id = ?",
            (campaign_id, *_owner(scope)),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Campaign {campaign_id!r} not found.")
        return row

    @staticmethod
    def _item_row(
        conn: sqlite3.Connection, scope: Scope, campaign_id: str, item_id: str
    ) -> sqlite3.Row:
        row: sqlite3.Row | None = conn.execute(
            "SELECT * FROM content_items "
            "WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
            (item_id, campaign_id, *_owner(scope)),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Content {item_id!r} not found.")
        return row

    def _log(
        self, conn: sqlite3.Connection, scope: Scope, campaign_id: str, entry: ActivityEntry
    ) -> None:
        log(conn, self._database, scope, campaign_id, entry)

    def _json(self, value: BriefDraft | Artifact) -> str:
        clean = self._database.clean(value.model_dump(mode="json"))
        try:
            type(value).model_validate(clean)
        except ValidationError:  # "[REDACTED]" can be longer than the secret it replaces
            raise ConfigurationError(
                "A field with a key or password in it is too long. Remove the key."
            ) from None
        return json.dumps(clean)


def is_simulated(artifact: Artifact) -> bool:
    """Whether the offline demo wrote it and not a model."""
    return artifact.produced_by.provider == "fake"


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id


def _new_campaign_id() -> str:
    return f"cmp-{uuid.uuid4().hex[:12]}"


def stale_version(newest: ContentVersion, base: int) -> ConflictError:
    by = f" by {newest.saved_by}" if newest.saved_by else ""
    return ConflictError(
        f"Version {newest.number} was saved{by} after you opened version {base}. "
        "Your text was not saved."
    )


def _marks(values: Sequence[str]) -> str:
    return ", ".join("?" for _ in values)


def _check_revision(row: sqlite3.Row, revision: int) -> None:
    if row["revision"] != revision:
        by = f" by {row['changed_by']}" if row["changed_by"] else ""
        raise ConflictError(
            f"The campaign was changed{by} after you opened it "
            f"(revision {row['revision']}, yours is {revision}). Your change was not saved."
        )


def _changed_fields(before: Campaign, after: Campaign) -> tuple[str, ...]:
    """The names of what a person changed, with the brief's own fields one by one."""
    names = [f for f in ("name", "workflow") if getattr(before, f) != getattr(after, f)]
    names += [
        f for f in BriefDraft.model_fields if getattr(before.brief, f) != getattr(after.brief, f)
    ]
    others = {"skip_steps": "skip_steps", "dates": "dates", "brand_id": "brand"}
    names += [n for f, n in others.items() if getattr(before, f) != getattr(after, f)]
    return tuple(names)


def _campaign(row: sqlite3.Row) -> Campaign:
    return Campaign(
        id=row["id"],
        name=row["name"],
        workflow=row["workflow"],
        status=CampaignStatus(row["status"]),
        brief=BriefDraft.model_validate_json(row["brief_json"]),
        skip_steps=tuple(json.loads(row["skip_steps_json"])),
        brand_id=row["brand_id"],
        audience=AudienceUse(id=row["audience_id"], revision=row["audience_revision"])
        if row["audience_id"]
        else None,
        dates=CampaignDates(start=row["starts_on"], end=row["ends_on"]),
        sources_digest=row["sources_digest"],
        revision=row["revision"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        archived_at=row["archived_at"],
    )


def _run(row: sqlite3.Row) -> CampaignRun:
    return CampaignRun(
        run_id=row["run_id"],
        campaign_id=row["campaign_id"],
        brief_digest=row["brief_digest"],
        status=row["status"],
        settled=bool(row["settled"]),
        started_at=row["started_at"],
    )


def _item(row: sqlite3.Row) -> ContentItem:
    return ContentItem(
        id=row["id"],
        campaign_id=row["campaign_id"],
        name=row["name"],
        kind=row["kind"],
        created_at=row["created_at"],
    )


def _version(row: sqlite3.Row) -> ContentVersion:
    return ContentVersion(
        item_id=row["item_id"],
        number=row["number"],
        artifact=Artifact.model_validate_json(row["artifact_json"]),
        origin=VersionOrigin(row["origin"]),
        brief_digest=row["brief_digest"],
        run_id=row["run_id"],
        simulated=bool(row["simulated"]),
        restored_from=row["restored_from"],
        note=row["note"],
        created_at=row["created_at"],
        saved_by=row["saved_by"],
        critic_passed=None if row["critic_passed"] is None else bool(row["critic_passed"]),
    )
