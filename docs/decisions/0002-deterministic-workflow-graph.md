# ADR-002: Deterministic workflow graph and a constrained planner

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Open conversations between agents are hard to test, can loop and use up tokens, and do not fit the quotas
of a free tier.

## Decision

- A workflow is a validated directed graph without cycles. Which step runs next follows from the graph
  and not from a model.
- The only loops are revisions after a review and repairs of an invalid answer. Both have a hard limit.
- A planner can only choose a registered workflow and leave out steps that the workflow declares as
  optional. The default planner works by rules. A planner that asks a model is optional: code checks its
  proposal against what it was offered, and the command line falls back to the rules if the proposal is
  refused.

## Consequences

- A run can be repeated and tested offline.
- Planning is less free than with autonomous agents. That is intended.
- [ADR-072](0072-suggested-campaign-type.md) uses the planner that asks a model to suggest a campaign
  type in the app.

## Alternatives

- *Agents that decide together what happens next.* They can find steps that nobody planned. Their cost
  and their end cannot be predicted.
