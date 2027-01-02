# ADR-001: Evolve version 1.1 in place

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Version 1.1 was healthy: 82 tests, 94% branch coverage, and documentation that matched the code
([audit of 2026-11-10](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/PROJECT_AUDIT.md)).
A rewrite would have thrown away tested retry code and the regression suite.

## Decision

- The layout `src/campaign_forge`, the public Python API of version 1, its commands `run` and `batch`,
  and the format of their output stay.
- The workflow engine is built beside them. `CampaignWorkflow` then becomes a facade over the engine
  ([ADR-023](0023-v1-workflow-on-the-engine.md)).

## Consequences

- The tests of version 1 keep passing. An intentional change to one of them is recorded in the changelog.
- The package carries adapter code for version 1, such as the `legacy.*` agents. It was planned to last
  until the next major version. Version 3 still has it.
