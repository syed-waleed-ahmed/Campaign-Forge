# ADR-023: The version 1 workflow runs on the engine

- **Status:** accepted
- **Date:** 2026-11-10

## Context

The engine was finished, and the workflow of version 1 still ran beside it, outside the policy for free
providers ([ADR-020](0020-v1-client-outside-free-only.md)).

## Decision

- The four agents of version 1 are registered as `legacy.*`, and `CampaignWorkflow` runs the workflow
  `classic-campaign` on the engine.
- A client that a caller passes in, as the tests of version 1 do, is adapted to the provider interface.
- The keys of version 1 in `CF_AGENT_OVERRIDES`, such as `manager` and `research`, also apply to the
  `legacy.*` agents.

## Consequences

- The signature, the results and the exceptions of version 1 are the same.
- `CF_FREE_ONLY` applies to `campaign-forge run` and `batch`. A paid provider such as OpenAI needs
  `CF_FREE_ONLY=false`.
