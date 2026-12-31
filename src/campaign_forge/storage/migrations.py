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
        2,
        "campaign dates, fact sheets, approvals and the activity log",
        (
            "ALTER TABLE campaigns ADD COLUMN starts_on TEXT",
            "ALTER TABLE campaigns ADD COLUMN ends_on TEXT",
            """CREATE TABLE facts (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                label TEXT NOT NULL,
                kind TEXT NOT NULL,
                value TEXT NOT NULL,
                source TEXT NOT NULL,
                former_json TEXT NOT NULL,
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX facts_by_campaign ON facts (org_id, user_id, campaign_id, created_at)",
            """CREATE TABLE approvals (
                item_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                brief_digest TEXT NOT NULL,
                brief_json TEXT NOT NULL,
                approved_at TEXT NOT NULL,
                PRIMARY KEY (item_id, number)
            )""",
            "CREATE INDEX approvals_by_campaign ON approvals (org_id, user_id, campaign_id)",
            # item_id is empty for a note that is accepted in every text of the campaign.
            """CREATE TABLE accepted_notes (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                key TEXT NOT NULL,
                quote TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (campaign_id, item_id, key)
            )""",
            # AUTOINCREMENT: a number is never given twice, so the pages of the log hold still.
            """CREATE TABLE activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                run_id TEXT,
                entry_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX activity_by_campaign ON activity (org_id, user_id, campaign_id, id)",
            "CREATE TRIGGER activity_is_final BEFORE UPDATE ON activity "
            "BEGIN SELECT RAISE(ABORT, 'an activity entry cannot be changed'); END",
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
        4,
        "archive, audiences, and the brand of a campaign",
        (
            "ALTER TABLE campaigns ADD COLUMN archived_at TEXT",
            "ALTER TABLE campaigns ADD COLUMN brand_id TEXT",
            "ALTER TABLE campaigns ADD COLUMN audience_id TEXT",
            "ALTER TABLE campaigns ADD COLUMN audience_revision INTEGER",
            """CREATE TABLE audiences (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                profile_json TEXT NOT NULL,
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX audiences_by_tenant ON audiences (org_id, user_id)",
            # A brand check that is a run of its own. What it looked at is in the run.
            """CREATE TABLE brand_checks (
                run_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                started_at TEXT NOT NULL
            )""",
            "CREATE INDEX brand_checks_by_campaign "
            "ON brand_checks (org_id, user_id, campaign_id, started_at)",
        ),
    ),
    Migration(
        5,
        "imported results, targets and the landing page",
        (
            """CREATE TABLE performance_imports (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                name TEXT NOT NULL,
                digest TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                skipped INTEGER NOT NULL,
                first_day TEXT NOT NULL,
                last_day TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (campaign_id, number),
                UNIQUE (campaign_id, digest)
            )""",
            """CREATE TABLE performance_rows (
                import_id TEXT NOT NULL,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                day TEXT NOT NULL,
                channel TEXT NOT NULL,
                channel_key TEXT NOT NULL,
                tag TEXT NOT NULL,
                impressions INTEGER,
                clicks INTEGER,
                conversions REAL,
                spend REAL,
                revenue REAL
            )""",
            "CREATE INDEX performance_rows_by_day ON performance_rows "
            "(org_id, user_id, campaign_id, day, channel_key, number)",
            "CREATE INDEX performance_rows_by_import ON performance_rows (import_id)",
            """CREATE TABLE campaign_measurement (
                campaign_id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                landing_url TEXT NOT NULL,
                targets_json TEXT NOT NULL
            )""",
        ),
    ),
    Migration(
        6,
        "options for a part of a text, and the assistant's conversation",
        (
            # 1: the run changed one text on request, so a later run takes no step from it.
            "ALTER TABLE campaign_runs ADD COLUMN one_text INTEGER NOT NULL DEFAULT 0",
            """CREATE TABLE text_options (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                run_id TEXT NOT NULL UNIQUE,
                origin TEXT NOT NULL,
                version INTEGER NOT NULL,
                part TEXT NOT NULL,
                instruction TEXT NOT NULL,
                artifact_json TEXT NOT NULL,
                state TEXT NOT NULL,
                applied_version INTEGER,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX text_options_by_item ON text_options (org_id, user_id, item_id, state)",
            """CREATE TABLE assistant_turns (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                run_id TEXT NOT NULL UNIQUE,
                question TEXT NOT NULL,
                about TEXT,
                state TEXT NOT NULL,
                answer TEXT NOT NULL,
                error TEXT,
                retry_after REAL,
                refused_json TEXT NOT NULL,
                unknown_json TEXT NOT NULL,
                summary TEXT NOT NULL,
                model TEXT,
                simulated INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                answered_at TEXT,
                UNIQUE (campaign_id, number)
            )""",
            """CREATE TABLE assistant_proposals (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                change_json TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                UNIQUE (turn_id, position)
            )""",
            "CREATE INDEX assistant_proposals_by_campaign ON assistant_proposals (campaign_id)",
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
    Migration(
        8,
        "what the critic said of each text, and answered suggestions",
        (
            # NULL for a text that no critic has judged, and for versions from before this
            # change. critic is the agent with the version of its prompt.
            "ALTER TABLE content_versions ADD COLUMN critic TEXT",
            "ALTER TABLE content_versions ADD COLUMN critic_passed INTEGER",
            # The input the text was written for. The same key again: written again.
            "ALTER TABLE content_versions ADD COLUMN request_key TEXT",
            # Only the hash of a phrase, which comes from a private text.
            """CREATE TABLE answered_suggestions (
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                brand_id TEXT NOT NULL,
                phrase_hash TEXT NOT NULL,
                answered_at TEXT NOT NULL,
                PRIMARY KEY (org_id, user_id, brand_id, phrase_hash)
            )""",
        ),
    ),
    Migration(
        9,
        "deliveries of single posts and emails to Buffer and Brevo",
        (
            # The name of the table is older than its other two destinations.
            "ALTER TABLE webhook_deliveries ADD COLUMN destination TEXT NOT NULL DEFAULT 'webhook'",
            # The post or the email in the text. NULL: the whole text.
            "ALTER TABLE webhook_deliveries ADD COLUMN part INTEGER",
            # The channel or the sender at the other service.
            "ALTER TABLE webhook_deliveries ADD COLUMN target TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE webhook_deliveries ADD COLUMN target_name TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE webhook_deliveries ADD COLUMN mode TEXT",
            "ALTER TABLE webhook_deliveries ADD COLUMN due_at TEXT",
            # 1: a request that must not be repeated is on its way.
            "ALTER TABLE webhook_deliveries ADD COLUMN sending INTEGER NOT NULL DEFAULT 0",
            # What was made there.
            "ALTER TABLE webhook_deliveries ADD COLUMN remote_id TEXT",
            "ALTER TABLE webhook_deliveries ADD COLUMN remote_url TEXT",
            # What stands for the words of the post or the email as they were sent off.
            "ALTER TABLE webhook_deliveries ADD COLUMN digest TEXT",
        ),
    ),
    Migration(
        10,
        "results that a service was asked for, and what web analytics counted",
        (
            "ALTER TABLE performance_imports ADD COLUMN source TEXT NOT NULL DEFAULT 'file'",
            "ALTER TABLE performance_imports ADD COLUMN limits_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE performance_imports ADD COLUMN names_json TEXT NOT NULL DEFAULT '[]'",
            # Not columns of performance_rows: the two are replaced by different rules, and
            # the queries on files stay as fast as they are.
            """CREATE TABLE website_rows (
                import_id TEXT NOT NULL,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                number INTEGER NOT NULL,
                day TEXT NOT NULL,
                channel TEXT NOT NULL,
                channel_key TEXT NOT NULL,
                tag TEXT NOT NULL,
                visits INTEGER NOT NULL,
                key_events REAL NOT NULL
            )""",
            "CREATE INDEX website_rows_by_day ON website_rows (org_id, user_id, campaign_id, day)",
            "CREATE INDEX website_rows_by_import ON website_rows (import_id)",
        ),
    ),
    Migration(
        11,
        "the sources of a campaign",
        (
            """CREATE TABLE campaign_sources (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                url TEXT NOT NULL,
                dated TEXT,
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX campaign_sources_by_campaign "
            "ON campaign_sources (org_id, user_id, campaign_id, created_at)",
            # What the sources say, in short. NULL: the campaign has none.
            "ALTER TABLE campaigns ADD COLUMN sources_digest TEXT",
        ),
    ),
    Migration(
        12,
        "members of a workspace, and who did what",
        (
            # org_id and user_id say whose data the member works on. password_hash is NULL until
            # the person has chosen one. Of a link there is only the hash of its token.
            """CREATE TABLE members (
                id TEXT PRIMARY KEY,
                org_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL,
                password_hash TEXT,
                link_hash TEXT UNIQUE,
                link_expires_at TEXT,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX members_by_workspace ON members (org_id, user_id)",
            # NULL for the user of the computer and for an API key.
            "ALTER TABLE browser_sessions ADD COLUMN member_id TEXT",
            # The name at that time. NULL if it was no member, and from before this change.
            "ALTER TABLE approvals ADD COLUMN approved_by TEXT",
            "ALTER TABLE content_versions ADD COLUMN saved_by TEXT",
            "ALTER TABLE assistant_turns ADD COLUMN asked_by TEXT",
            "ALTER TABLE webhook_deliveries ADD COLUMN sent_by TEXT",
        ),
    ),
    Migration(
        13,
        "who changed a campaign, a fact, a source and an audience",
        (
            # The member who gave the row its revision, by the name at that time. NULL if it was
            # no member, and from before this change. The brands are a table of the memory store,
            # which gives them the same column (memory/sqlite.py).
            "ALTER TABLE campaigns ADD COLUMN changed_by TEXT",
            "ALTER TABLE facts ADD COLUMN changed_by TEXT",
            "ALTER TABLE campaign_sources ADD COLUMN changed_by TEXT",
            "ALTER TABLE audiences ADD COLUMN changed_by TEXT",
        ),
    ),
)
