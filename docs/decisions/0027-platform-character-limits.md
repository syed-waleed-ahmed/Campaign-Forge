# ADR-027: Platform character limits are code

- **Status:** accepted, changed by [ADR-039](0039-items-over-a-hard-limit.md)
- **Date:** 2026-11-10

## Context

A platform refuses an ad that is too long, or cuts it off, and a model does not always keep to a limit.

## Decision

A table in the code has the limits by platform. Each is hard or recommended.

| Platform | Hard | Recommended |
| --- | --- | --- |
| Google Search | headline 30, description 90 | |
| X | post 280 | |
| Meta | | headline 40, text 125 |
| LinkedIn | | headline 70, text 150 |
| TikTok | | text 100 |

The contract enforces a hard limit: the model is asked to shorten. A recommended limit only gives a
warning.

## Consequences

- The values are the commonly published ones. Platforms change them, so they have to be checked before
  publishing.
- A changed limit is one line in the code, covered by tests. The app reads the limits from there
  ([ADR-050](0050-one-form-for-every-text.md)).
- [ADR-039](0039-items-over-a-hard-limit.md) says what happens when a repair does not help.
