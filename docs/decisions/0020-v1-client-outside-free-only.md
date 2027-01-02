# ADR-020: The version 1 client outside `FREE_ONLY` during the migration

- **Status:** superseded by [ADR-023](0023-v1-workflow-on-the-engine.md)
- **Date:** 2026-11-10

## Context

The router of version 2.0 enforces [ADR-010](0010-free-only-and-no-silent-substitution.md). The client of
version 1 called whatever address `CF_BASE_URL` named, and its documents named OpenAI as an example. A
policy there would have broken existing setups before the engine that replaced them existed.

## Decision

The client of version 1 kept its behaviour until the engine ran its workflow.

## Consequences

[ADR-023](0023-v1-workflow-on-the-engine.md) moved that workflow to the engine and the router, so the
policy applies to the app, the API and every command. Only Python code that builds an `LLMClient` itself is
outside it ([free tier policy](../FREE_TIER_POLICY.md)).
