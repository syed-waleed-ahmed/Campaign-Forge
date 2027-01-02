# ADR-038: Four live runs a day on the owner's key

- **Status:** superseded by [ADR-076](0076-one-app.md)
- **Date:** 2026-12-23

## Context

[ADR-037](0037-public-live-mode.md) allowed five live runs a day on the key of the owner. Groq lowered
its free limit from 1,000 to 100 requests a day for each model, and five runs of 25 calls could ask for
125.

## Decision

The limit was four runs a day, so that the planned calls stayed within 100.

## Consequences

[ADR-076](0076-one-app.md) removed the live mode and its limits. The
[free-tier policy](../FREE_TIER_POLICY.md) has the quotas that matter for a person's own key.
