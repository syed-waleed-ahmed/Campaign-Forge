# ADR-017: No live model calls in CI

- **Status:** accepted
- **Date:** 2026-11-10

## Context

A model answers differently each time, and the free quotas are small.

## Decision

- CI uses the simulated provider and the offline evaluation only.
- A live evaluation is started by a person. Its results are recorded with the date, the provider and the
  model, and never invented or estimated.

## Consequences

- The checks need no key, cost nothing and give the same result every time.
- They cannot notice that a provider retired a model or changed a limit.
  `scripts/provider_smoke.py --live` asks for that ([ADR-028](0028-groq-default-model.md)).
- There is no scheduled live evaluation. The [benchmarks](../BENCHMARKS.md) say when each measurement was
  made.
