# ADR-047: A listed fallback also answers during an outage

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A fallback answered only after a quota or a rate limit. When a provider was overloaded and the tries did
not help, the step failed although a working provider was listed.

## Decision

- A provider in `CF_FALLBACK_PROVIDERS` also answers when the first one is unavailable or times out after
  all its tries. Only listed providers answer, and the artifact records which one did
  ([ADR-010](0010-free-only-and-no-silent-substitution.md)).
- If the first provider is down and the fallback is at a limit, the run pauses with that limit as the
  reason. An outage alone fails the step.
- A refused key or a rejected request starts no fallback, because a person has to correct it.

## Consequences

- Every call tries the first provider again, so a long outage makes a run slow. Measured on 2026-12-29
  with a server that always answers 503: 19 seconds for each call with the default of 4 retries, and 73
  seconds with 6.
- Calls that time out take longer: about 5 minutes by calculation with the defaults. A smaller
  `CF_MAX_RETRIES` or `CF_REQUEST_TIMEOUT` reaches the fallback sooner.
