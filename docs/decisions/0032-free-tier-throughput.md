# ADR-032: One request at a time, resume after a rate limit, long answers on the strong model

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Live runs at Groq on 2026-11-10 met three more limits after
[ADR-030](0030-free-tier-operating-envelope.md).

- Two requests at once under a limit of 1,000 output tokens a minute displaced each other until both had
  used up their tries.
- `qwen/qwen3.8-27b` also has a quota of 200,000 tokens in 24 hours. When it is used up, the pause that
  Groq names makes room for about one call only.
- The final brief of the version 1 workflow did not fit into 1,000 tokens. `openai/gpt-oss-120b` wrote
  2,500 tokens in one request.

## Decision

1. A profile limits how many requests are in flight. For Groq it is one. `CF_PROVIDER_CONCURRENCY`
   changes it, for example for a paid tier.
2. A run that paused for a rate limit can resume by itself, after the time that the provider names and a
   limited number of times: `campaign-forge execute --auto-resume N`. A used-up quota or budget is never
   resumed in this way.
3. The agents with the longest answers ask for the strong model. At Groq that is `openai/gpt-oss-120b`,
   which has a quota of its own.

## Consequences

- A day of Groq's free tier is enough for a few full campaigns.
- A model that the user sets with `CF_MODEL` still applies to every agent.
- [ADR-035](0035-cap-aware-routing.md) makes the third rule general, and
  [ADR-079](0079-waiting-for-the-provider-minute.md) adds a limit by requests a minute.
