# ADR-025: `openai` stays below 3 until a live test passes

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Version 3 of the `openai` package (3.49.0) was evaluated in a fresh environment. The tests and the type
check passed, a client could be built, and real errors of `httpx2` for rate limits, timeouts and refused
keys were mapped correctly. Nobody has called a provider with it.

## Decision

- The dependency stays `openai>=1.30,<3`.
- The tests of the provider take the HTTP module of the package from `tests/sdk_http.py`, so they run
  with both major versions.
- The limit is raised to `<4` once `python scripts/provider_smoke.py --live` passes with version 3.

## Consequences

- The migration is a small change with evidence.
- Until then the project gets only the fixes that are made for the 2.x releases.
