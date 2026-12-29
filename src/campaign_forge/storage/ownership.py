"""Which tables hold what belongs to a campaign, so that nothing outlives it."""

from __future__ import annotations

#: Everything that belongs to one campaign, apart from its own row. A new table with a
#: ``campaign_id`` or an ``item_id`` is added here. A test compares it with the database.
CAMPAIGN_TABLES: tuple[str, ...] = (
    "content_versions",
    "content_items",
    "campaign_runs",
    "facts",
    "approvals",
    "accepted_notes",
    "activity",
    "performance_rows",
    "performance_imports",
    "campaign_measurement",
    "webhook_deliveries",
    "text_options",
    "assistant_turns",
    "assistant_proposals",
)
