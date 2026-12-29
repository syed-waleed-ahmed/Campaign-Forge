"""The numbered changes to the campaign tables, oldest first.

A migration that was released is never edited: databases that have it do not run it again.
Add a new one instead.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        1,
        "campaigns, content versions and browser sessions",
        (
            """CREATE TABLE campaigns (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                workflow TEXT NOT NULL,
                status TEXT NOT NULL,
                brief_json TEXT NOT NULL,
                skip_steps_json TEXT NOT NULL,
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX campaigns_by_change ON campaigns (org_id, user_id, updated_at, id)",
            """CREATE TABLE campaign_runs (
                run_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                brief_digest TEXT NOT NULL,
                status TEXT NOT NULL,
                settled INTEGER NOT NULL,
                started_at TEXT NOT NULL
            )""",
            "CREATE INDEX campaign_runs_by_campaign "
            "ON campaign_runs (org_id, user_id, campaign_id, started_at)",
            """CREATE TABLE content_items (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (campaign_id, name, kind)
            )""",
            """CREATE TABLE content_versions (
                item_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                artifact_json TEXT NOT NULL,
                origin TEXT NOT NULL,
                brief_digest TEXT NOT NULL,
                run_id TEXT,
                output_id TEXT,
                simulated INTEGER NOT NULL,
                restored_from INTEGER,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (item_id, number)
            )""",
            # output_id is the artifact of the run, so an output is taken over only once,
            # however often it is read.
            "CREATE UNIQUE INDEX content_versions_by_output "
            "ON content_versions (item_id, output_id) WHERE output_id IS NOT NULL",
            "CREATE TRIGGER content_versions_are_final BEFORE UPDATE ON content_versions "
            "BEGIN SELECT RAISE(ABORT, 'a content version cannot be changed'); END",
            """CREATE TABLE browser_sessions (
                token_hash TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )""",
        ),
    ),
    Migration(
        3,
        "the brief of every run, and custom workflows",
        (
            # NULL for runs from before this change.
            "ALTER TABLE campaign_runs ADD COLUMN brief_json TEXT",
            """CREATE TABLE custom_workflows (
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                id TEXT NOT NULL,
                definition_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (org_id, user_id, id)
            )""",
        ),
    ),
    Migration(
        7,
        "deliveries to the webhook",
        (
            """CREATE TABLE webhook_deliveries (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                campaign_name TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL,
                http_status INTEGER,
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                queued_at TEXT NOT NULL,
                last_attempt_at TEXT,
                next_attempt_at TEXT
            )""",
            "CREATE INDEX webhook_deliveries_by_time "
            "ON webhook_deliveries (org_id, user_id, created_at, id)",
            "CREATE INDEX webhook_deliveries_by_text ON webhook_deliveries (item_id, number)",
            "CREATE INDEX webhook_deliveries_due "
            "ON webhook_deliveries (next_attempt_at) WHERE status = 'waiting'",
        ),
    ),
)
