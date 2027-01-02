# ADR-031: Memory on SQLite from the standard library

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Brand profiles, the history of campaigns and notes have to last between runs, be searchable, belong to
exactly one tenant, and be deleted completely. The plan named Postgres for a hosted version. There was no
Postgres database to test against.

## Decision

- **Storage.** `campaign_forge.memory` defines the protocol `MemoryStore`. `SqliteMemoryStore` implements
  it with Python's own `sqlite3`, without a server or a package.
- **A scope on every call.** Every query filters by tenant, and no method reads across tenants.
- **Redaction before storage.** Configured secrets, and strings that look like keys, are removed from
  everything that is written.
- **Search.** The full-text search of SQLite (FTS5) is used where the build has it, and a slower `LIKE`
  search otherwise. A query is reduced to words, so the syntax of the search engine has no effect in it.
- **Limits.** A tenant has up to 100 brands and 2,000 documents of 20,000 characters.
- **Runs.** JSON files are the default. `CF_RUN_STORE=sqlite` puts them into the same file.
- **Memory is data.** A brand profile reaches a prompt only inside the frame for untrusted text.
- **No Postgres until it can be tested** against a real database.

## Consequences

- An installation on one computer gets lasting, searchable memory without any setup.
- Several servers on different computers cannot share it. [ADR-078](0078-tailscale-funnel.md) looked at
  Postgres again and left it out.
- The `LIKE` search matches parts of words, so it is less exact.
- [ADR-041](0041-campaigns-beside-runs.md) puts the campaigns into the same file, and
  [ADR-066](0066-deleted-text-is-overwritten.md) says how deleted text leaves it.
