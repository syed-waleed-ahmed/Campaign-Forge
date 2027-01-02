# ADR-021: Pin `openai` below 3

- **Status:** accepted, changed by [ADR-025](0025-keep-openai-below-3.md)
- **Date:** 2026-11-10

## Context

Version 1.1 declared `openai>=1.30` without an upper limit. Version 3 of that package replaced `httpx`
with a package of its own, `httpx2`. A fresh installation took the new version, and the tests failed
because they build the errors of the package from `httpx` objects.

## Decision

The dependency is `openai>=1.30,<3` until a migration is planned and tested.

## Consequences

- A fresh installation gets the newest 2.x release.
- A migration has to cover the transport, the way errors are built, and every test of the provider.
  [ADR-025](0025-keep-openai-below-3.md) says what has to pass first.
