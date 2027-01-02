# ADR-005: The engine drives the research, not the model

- **Status:** accepted
- **Date:** 2026-11-10

## Context

The models of the free tiers differ in how well they call tools, and a loop of tool calls that a model
controls is hard to limit.

## Decision

Research has fixed steps and one round:

1. The research agent returns a plan with at most two search queries.
2. Code runs the queries with the tools that the agent is allowed to use.
3. The agent writes its findings from the evidence that came back.

## Consequences

- Research works with every model that can write JSON.
- It can be tested with a simulated search.
- An agent cannot follow a lead from a first result with a second search.
