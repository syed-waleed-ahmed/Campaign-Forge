# ADR-028: Default model at Groq: `qwen/qwen3.8-27b`

- **Status:** accepted
- **Date:** 2026-11-10

## Context

The first live check, on 2026-11-10, found that Groq had retired the default model of version 1,
`llama-3.1-8b-instant`. Every live run failed with HTTP 404, which tests without a network could not
notice. A probe of the remaining text models showed that all of them support JSON and report their use of
tokens. The `gpt-oss` models also write hidden reasoning, which counts as output. `qwen/qwen3.8-27b` does
not, and used about a quarter of the tokens for the same answer.

## Decision

- The default model at Groq is `qwen/qwen3.8-27b`. Agents that need a stronger model get
  `openai/gpt-oss-120b`.
- A profile can add parameters for a model. The `gpt-oss` models are asked for little reasoning.
- The error for an unknown model says how to list the available ones.

## Consequences

- `scripts/provider_smoke.py --live --models` has to be run when a provider changes its models.
- The free limits were 8,000 tokens a minute and 1,000 requests a day for each model on that date. Groq
  has lowered the second one. The [free-tier policy](../FREE_TIER_POLICY.md) has the current numbers.
