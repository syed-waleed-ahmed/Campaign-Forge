# ADR-004: Typed artifacts with a basis for each claim

- **Status:** accepted
- **Date:** 2026-11-10

## Context

The agents of version 1 passed text from one to the next and did not mark what a model had assumed.
Agents that can be replaced need a fixed form for what they exchange, and research is only honest if a
reader can see what it rests on.

## Decision

- Agents exchange only artifacts. An artifact has a kind with a namespace and a version, such as
  `content.ads@1`, and a payload that a Pydantic model validates.
- A claim names its basis: given by the user, external source, stored memory, assumption of the model, or
  derived.
- A claim with an external source must cite the id of evidence that a tool retrieved. Models never create
  evidence.

## Consequences

- An agent can be replaced without a change to the engine.
- An invented citation fails the validation ([ADR-029](0029-research-tools.md)).
- Each agent needs a schema for its output.
