# Architecture decision records

Each record explains one decision behind Campaign Forge: what led to it, what was decided, and what
follows from it. Comments in the code and other documents name a record by its number, such as ADR-031.
The records are the history of the design. The [architecture](../ARCHITECTURE.md) describes the system as
it is, and the [changelog](../../CHANGELOG.md) what changed in each release.

## How to read a record

- A record says what was decided on its date. Its figures and the facts about other companies are those
  of that time.
- **Status:**
  - *accepted*: the decision holds.
  - *accepted, changed by another record*: the decision holds, except for what that record changes.
  - *accepted, completed*: the decision was about a piece of work that is finished.
  - *superseded by another record*: the decision does not hold any more. Only a short version is kept.
- The records of November 2026 come from the time when version 2.0 was built. The
  [plan](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/ROADMAP.md) and the
  [audit](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/PROJECT_AUDIT.md) that
  they started from are kept in the documentation of release 2.1.6.
- There is no ADR-045. The number was left out by mistake.

## Add a record

Write a record for a decision that is hard to take back, that somebody will ask about, or that rejects an
obvious alternative. A change that the code explains by itself needs none.

1. Take the next number. Name the file `NNNN-short-title.md`, with four digits.
2. Use the form below. Keep it short: the reason, the rule, the figures that it rests on, and its limits.
3. Add a row to the index, with the title of the record and its status.
4. If it changes or replaces another record, name it in the status of that record and in its row.

```markdown
# ADR-NNN: Title

- **Status:** accepted
- **Date:** YYYY-MM-DD

## Context

What led to the decision.

## Decision

What was decided.

## Consequences

What follows from it, with the limits.

## Alternatives

What was rejected and why. Leave this out if there was nothing to choose from.
```

`tests/security/test_architecture.py` compares the index with the files.

## Index

| Record | Decision | Status |
| --- | --- | --- |
| [ADR-001](0001-evolve-v1-in-place.md) | Evolve version 1.1 in place | accepted |
| [ADR-002](0002-deterministic-workflow-graph.md) | Deterministic workflow graph and a constrained planner | accepted |
| [ADR-003](0003-one-openai-compatible-provider.md) | One OpenAI-compatible provider plus vendor profiles | accepted |
| [ADR-004](0004-typed-artifacts-with-provenance.md) | Typed artifacts with a basis for each claim | accepted |
| [ADR-005](0005-engine-driven-research-loop.md) | The engine drives the research, not the model | accepted |
| [ADR-006](0006-streamlit-calls-the-core-in-process.md) | Streamlit calls the core in its own process | superseded by [ADR-076](0076-one-app.md) |
| [ADR-007](0007-dependency-policy.md) | A small core, with heavy dependencies in extras | accepted |
| [ADR-008](0008-no-visitor-data-in-the-public-demo.md) | No visitor data on a server in the public demo | accepted, changed by [ADR-068](0068-preview-without-a-server.md) and [ADR-076](0076-one-app.md) |
| [ADR-009](0009-threads-not-asyncio.md) | Threads, not asyncio | accepted |
| [ADR-010](0010-free-only-and-no-silent-substitution.md) | Free providers by default, and no silent substitution | accepted |
| [ADR-011](0011-numbers-are-computed-by-code.md) | Numbers are computed by code | accepted |
| [ADR-012](0012-agent-catalog-consolidation.md) | One agent for each output contract | accepted |
| [ADR-013](0013-revised-session-order.md) | Order of the build sessions for version 2.0 | accepted, completed with version 2.0.0 |
| [ADR-014](0014-one-architecture-document.md) | One architecture document during the migration | accepted, completed with version 2.0.0 |
| [ADR-015](0015-json-workflow-definitions.md) | Workflow definitions in JSON | accepted |
| [ADR-016](0016-python-3-10-floor.md) | Python 3.10 as the oldest version | superseded by [ADR-065](0065-python-3-11-image-and-backups.md) |
| [ADR-017](0017-no-live-model-calls-in-ci.md) | No live model calls in CI | accepted |
| [ADR-018](0018-studios-over-shared-views.md) | Studios are templates over shared views | superseded by [ADR-076](0076-one-app.md) |
| [ADR-019](0019-groq-as-the-live-default.md) | Groq as the default provider | accepted, changed by [ADR-076](0076-one-app.md) |
| [ADR-020](0020-v1-client-outside-free-only.md) | The version 1 client outside `FREE_ONLY` during the migration | superseded by [ADR-023](0023-v1-workflow-on-the-engine.md) |
| [ADR-021](0021-pin-openai-below-3.md) | Pin `openai` below 3 | accepted, changed by [ADR-025](0025-keep-openai-below-3.md) |
| [ADR-022](0022-engine-semantics.md) | Engine rules that the design left open | accepted, changed by [ADR-040](0040-revision-starts-from-its-draft.md) and [ADR-059](0059-critic-on-another-model.md) |
| [ADR-023](0023-v1-workflow-on-the-engine.md) | The version 1 workflow runs on the engine | accepted |
| [ADR-024](0024-cli-run-storage-and-exit-codes.md) | Run storage and exit codes of the command line | accepted |
| [ADR-025](0025-keep-openai-below-3.md) | `openai` stays below 3 until a live test passes | accepted |
| [ADR-026](0026-agent-library-design.md) | Design of the agent library | accepted, changed by [ADR-059](0059-critic-on-another-model.md) |
| [ADR-027](0027-platform-character-limits.md) | Platform character limits are code | accepted, changed by [ADR-039](0039-items-over-a-hard-limit.md) |
| [ADR-028](0028-groq-default-model.md) | Default model at Groq: `qwen/qwen3.8-27b` | accepted |
| [ADR-029](0029-research-tools.md) | Research only searches, and cites only what it retrieved | accepted |
| [ADR-030](0030-free-tier-operating-envelope.md) | Operating limits of a free tier | accepted, changed by [ADR-059](0059-critic-on-another-model.md) |
| [ADR-031](0031-memory-on-sqlite.md) | Memory on SQLite from the standard library | accepted |
| [ADR-032](0032-free-tier-throughput.md) | One request at a time, resume after a rate limit, long answers on the strong model | accepted |
| [ADR-033](0033-streamlit-app.md) | The Streamlit app | superseded by [ADR-076](0076-one-app.md) |
| [ADR-034](0034-api-service-layer.md) | API with a service layer, one tenant for each key, closed by default | accepted, changed by [ADR-043](0043-campaign-api-and-browser-sessions.md) and [ADR-053](0053-stored-custom-workflows.md) |
| [ADR-035](0035-cap-aware-routing.md) | Long answers go to the strong model of the provider | accepted |
| [ADR-036](0036-evaluation-lab.md) | Evaluation Lab with baselines, and no invented data | accepted |
| [ADR-037](0037-public-live-mode.md) | Public live mode of the Streamlit app | superseded by [ADR-076](0076-one-app.md) |
| [ADR-038](0038-owner-key-live-runs.md) | Four live runs a day on the owner's key | superseded by [ADR-076](0076-one-app.md) |
| [ADR-039](0039-items-over-a-hard-limit.md) | Items over a hard limit are left out when the repair fails | accepted |
| [ADR-040](0040-revision-starts-from-its-draft.md) | A revision starts from its draft, and the best version wins | accepted |
| [ADR-041](0041-campaigns-beside-runs.md) | Campaigns beside the runs, with append-only versions | accepted, changed by [ADR-049](0049-approval-dates-and-launch-check.md) and [ADR-051](0051-new-run-takes-over-valid-steps.md) |
| [ADR-042](0042-numbered-migrations.md) | Numbered migrations, with a copy of the file first | accepted |
| [ADR-043](0043-campaign-api-and-browser-sessions.md) | `/api/v2` for campaigns, and browser sessions | accepted, changed by [ADR-073](0073-team-workspace-and-roles.md) |
| [ADR-044](0044-react-app-for-campaigns.md) | A React app for campaigns | accepted, changed by [ADR-076](0076-one-app.md) |
| [ADR-046](0046-gemini-default-models.md) | Default models at Gemini, with another model as critic | accepted, changed by [ADR-047](0047-fallback-during-an-outage.md) |
| [ADR-047](0047-fallback-during-an-outage.md) | A listed fallback also answers during an outage | accepted |
| [ADR-048](0048-fact-sheet-per-campaign.md) | A fact sheet for each campaign, compared with its texts by code | accepted |
| [ADR-049](0049-approval-dates-and-launch-check.md) | Approved versions, campaign dates, a launch check and an activity log | accepted, changed by [ADR-055](0055-brands-and-audiences.md) and [ADR-059](0059-critic-on-another-model.md) |
| [ADR-050](0050-one-form-for-every-text.md) | One form for every text, with limits and notes from the server | accepted |
| [ADR-051](0051-new-run-takes-over-valid-steps.md) | A new run takes over the steps that still hold | accepted |
| [ADR-052](0052-light-polling-and-a-run-lock.md) | A light request follows a run, and a file lock says who executes it | accepted, changed by [ADR-082](0082-command-line-run-lock.md) |
| [ADR-053](0053-stored-custom-workflows.md) | Custom workflows are stored, and checked again when they are read | accepted |
| [ADR-054](0054-managing-campaigns.md) | Managing campaigns: paging, copies, an archive and deletion | accepted |
| [ADR-055](0055-brands-and-audiences.md) | Brands and audiences for campaigns | accepted |
| [ADR-056](0056-results-from-imported-files.md) | Results come from imported files | accepted, changed by [ADR-074](0074-results-from-google-analytics.md) |
| [ADR-057](0057-files-for-other-tools.md) | Files for other tools, with the origin of each text | accepted |
| [ADR-058](0058-brief-options-and-claim-rules.md) | Optional brief fields, a language for the texts, and claim rules by language | accepted |
| [ADR-059](0059-critic-on-another-model.md) | The critic is another model than the writer, and answers yes/no questions | accepted |
| [ADR-060](0060-provider-enforced-answer-shape.md) | The provider enforces the shape of an answer where it documents that | accepted |
| [ADR-061](0061-change-one-text-on-request.md) | One text changes on request, and code keeps the rest | accepted |
| [ADR-062](0062-assistant-proposes-user-applies.md) | The assistant proposes, code checks, the user applies | accepted |
| [ADR-063](0063-observability-without-a-service.md) | Runs are observed through their record and the log | accepted, changed by [ADR-082](0082-command-line-run-lock.md) |
| [ADR-064](0064-signed-webhook.md) | A signed webhook for approved texts, sent when a person asks | accepted |
| [ADR-065](0065-python-3-11-image-and-backups.md) | Python 3.11, one image with the app, and backups in one file | accepted |
| [ADR-066](0066-deleted-text-is-overwritten.md) | Deleted text is overwritten at once | accepted |
| [ADR-067](0067-counting-what-people-change.md) | What people change is counted, and only a person draws a conclusion | accepted |
| [ADR-068](0068-preview-without-a-server.md) | The preview is the app on a recording, without a server | accepted |
| [ADR-069](0069-app-navigation-in-plain-css.md) | Navigation, sheets and icons in plain CSS | accepted |
| [ADR-070](0070-buffer-and-brevo-drafts.md) | Approved posts go to Buffer and approved emails to Brevo, as drafts | accepted, changed by [ADR-077](0077-refusals-and-stored-service-words.md) |
| [ADR-071](0071-campaign-sources.md) | A campaign has its own sources | accepted |
| [ADR-072](0072-suggested-campaign-type.md) | A model suggests the type of a campaign, and a person chooses it | accepted |
| [ADR-073](0073-team-workspace-and-roles.md) | A team shares one workspace, with roles and passwords | accepted, changed by [ADR-077](0077-refusals-and-stored-service-words.md), [ADR-078](0078-tailscale-funnel.md) and [ADR-080](0080-deleting-a-run-record.md) |
| [ADR-074](0074-results-from-google-analytics.md) | Results from a service, after a look at them: Google Analytics | accepted, changed by [ADR-075](0075-results-from-buffer-and-brevo.md) |
| [ADR-075](0075-results-from-buffer-and-brevo.md) | Buffer and Brevo give the totals of what was sent there | accepted |
| [ADR-076](0076-one-app.md) | One app: the campaign app | accepted |
| [ADR-077](0077-refusals-and-stored-service-words.md) | A refusal names who was first, and stored words of a service have no address | accepted |
| [ADR-078](0078-tailscale-funnel.md) | One computer online with Tailscale Funnel | accepted |
| [ADR-079](0079-waiting-for-the-provider-minute.md) | A request waits for its turn in the provider's minute | accepted |
| [ADR-080](0080-deleting-a-run-record.md) | An owner can delete the record of a run without a campaign | accepted, changed by [ADR-082](0082-command-line-run-lock.md) |
| [ADR-081](0081-critic-doubts-at-approval.md) | The doubts of the critic are shown at the approval, and block nothing | accepted |
| [ADR-082](0082-command-line-run-lock.md) | The command line takes the lock of a run too | accepted |
