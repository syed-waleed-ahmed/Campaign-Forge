# ADR-010: Free providers by default, and no silent substitution

- **Status:** accepted
- **Date:** 2026-11-10

## Context

A user of a free tier must not get a bill by surprise, and must know which model wrote a text.

## Decision

- `CF_FREE_ONLY` is `true` by default. Only providers whose profile says that they have a free tier can
  run.
- Another provider answers only if the user lists it in `CF_FALLBACK_PROVIDERS`. Every artifact records
  the provider and the model that really answered.
- The documents say plainly that the program cannot see the billing of an account, and advise a key from
  an account without a payment method ([free-tier policy](../FREE_TIER_POLICY.md)).

## Consequences

- Without a listed fallback, a used-up quota pauses a run. The run is not moved to another provider.
- A paid provider needs `CF_FREE_ONLY=false`.
- [ADR-047](0047-fallback-during-an-outage.md) says when a listed fallback answers.
  [ADR-035](0035-cap-aware-routing.md) and [ADR-059](0059-critic-on-another-model.md) choose another
  model of the same provider and free tier, and the record of the run names it.
