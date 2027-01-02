# ADR-035: Long answers go to the strong model of the provider

- **Status:** accepted
- **Date:** 2026-11-11

## Context

The first live full campaign that completed, on 2026-11-11, had no social calendar. The step needed up to
1,500 tokens, and its model allows 1,000 for each request. [ADR-032](0032-free-tier-throughput.md) had
moved two agents to another model by hand.

## Decision

The router knows how long an answer may be. If that is more than the default model allows, and the strong
model of the same provider allows it, the strong model answers. A model that the user chose is never
replaced: this covers `CF_MODEL`, `CF_PROVIDER_MODELS` and `CF_AGENT_OVERRIDES`.

## Consequences

- The switch stays within one provider and its free tier, and it is logged.
- At Groq, a campaign uses two models with separate daily quotas.
- The record of a run names the model that answered.
