# ADR-041: Campaigns beside the runs, with append-only versions

- **Status:** accepted, changed by [ADR-049](0049-approval-dates-and-launch-check.md) and
  [ADR-051](0051-new-run-takes-over-valid-steps.md)
- **Date:** 2026-12-29

## Context

A run has a brief and outputs, and nothing lasts beyond it. A brief cannot be a draft, a text cannot be
changed after the run, and a second run knows nothing of the first.

## Decision

- The package `storage` holds campaigns, their runs, texts and versions of texts, in the same SQLite file
  as the memory. One file is one backup, and one command deletes everything of a tenant.
  `CampaignService` is the only way to them.
- **Versions are append-only.** Generating, editing and restoring each add a version. None is changed,
  and none is deleted on its own.
- **A change that started from an old state is refused.** A campaign has a revision, and an edit names
  the version that it started from. A mismatch is a conflict, and nothing is overwritten.
- **The plan is a dry run.** The service runs the workflow with the offline answers and reads which steps
  ran, so there is no second copy of the engine's rules.
- **Results are taken over when the run ends, and again on every read.** A crash in between loses
  nothing, because taking over twice adds nothing.
- A version keeps a digest of the brief that it was written from, so a brief that is changed and changed
  back makes no text outdated.

## Consequences

- The engine and `/api/v1` know nothing of campaigns. A run that a campaign starts is an ordinary run.
- A tenant can have 1,000 campaigns, and a text 500 versions.
- [ADR-049](0049-approval-dates-and-launch-check.md) adds the states "active" and "completed" to "draft"
  and "planned". [ADR-051](0051-new-run-takes-over-valid-steps.md) marks a text as outdated only if the
  change affects it.
