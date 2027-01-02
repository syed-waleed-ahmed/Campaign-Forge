# ADR-012: One agent for each output contract

- **Status:** accepted
- **Date:** 2026-11-10

## Context

The project brief named 37 agents, and several overlapped: three of them wrote copy, and three reviewed
texts.

## Decision

- An agent exists only if it has an output contract of its own. A variation in tone, length or platform
  is a parameter.
- This gave 28 agents, built in two waves of 11 and 17.

## Consequences

- The library has two agents more today, each with its own contract: the option writer
  ([ADR-061](0061-change-one-text-on-request.md)) and the planner
  ([ADR-072](0072-suggested-campaign-type.md)). The [agent catalog](../AGENT_CATALOG.md) describes all of
  them.
- The names of the project brief are not class names.
