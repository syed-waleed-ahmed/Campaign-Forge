# ADR-030: Operating limits of a free tier

- **Status:** accepted, changed by [ADR-059](0059-critic-on-another-model.md)
- **Date:** 2026-11-10

## Context

The first live evaluations at Groq, on 2026-11-10, failed completely: 0 of 10 briefs with the workflow of
version 1, and 0 of 2 full campaigns. Three causes were measured.

- `qwen/qwen3.8-27b` allows 1,000 output tokens a minute, and the length that a request asks for counts
  before the answer. A request for more is refused as too large.
- Answers that were cut off at 800 tokens failed the whole step.
- Each wait for the next minute took about 45 seconds and pushed steps over their limit of 120 seconds.

## Decision

1. A profile holds the largest answer that a model allows, and a request never asks for more.
2. "Request too large" is a permanent error with advice, and not a rate limit that is tried again.
3. An answer that was cut off is asked for once more, in fewer words. The second try counts for the
   budget.
4. A step has 900 seconds by default. Waiting for a rate limit is normal.
5. The prompts for long texts ask for less.

## Consequences

- A full campaign on the free tier is slow, but its time and its cost are limited.
- [ADR-035](0035-cap-aware-routing.md) sends long answers to another model of the same provider, and
  [ADR-059](0059-critic-on-another-model.md) gives the second try more room.
- A provider with higher limits skips the waits.
