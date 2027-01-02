# ADR-009: Threads, not asyncio

- **Status:** accepted
- **Date:** 2026-11-10

## Context

A run waits for model providers most of the time. Version 1 already ran several campaigns at once in a
pool of threads, the client of the `openai` package can be shared between threads, and Streamlit, the
first web app, was synchronous.

## Decision

The transport stays synchronous. Threads run campaigns beside each other in a batch, and steps that do
not depend on each other within a run.

## Consequences

- A run in the server takes threads and not a task of the event loop, so the number of active runs is
  limited ([ADR-034](0034-api-service-layer.md)).
- A step that exceeds its time limit cannot be stopped from outside. It ends at its next model call
  ([ADR-022](0022-engine-semantics.md)).
- An asynchronous client stays possible as an optimisation.
