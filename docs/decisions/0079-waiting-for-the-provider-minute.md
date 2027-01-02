# ADR-079: A request waits for its turn in the provider's minute

- **Status:** accepted
- **Date:** 2026-12-31

## Context

Google's free tier takes 15 requests a minute for a Flash-Lite model and 5 for a larger Flash model. A
full campaign makes 16 calls or more in about two minutes. On 2026-12-31 a live campaign got HTTP 429 for
the sixteenth request. The run finished, but the request had used one of its tries.

## Decision

- A profile names the requests a minute that a free tier takes, by model. One more than that within 65
  seconds waits before it is sent. Every try is a request.
- It is 65 seconds and not 60, because a request takes a moment to arrive and the minute of the provider
  starts at another second.
- A request takes its turn at the moment when it is sent, after every other wait.
- Only Gemini has numbers. Groq keeps its limit of one request at a time
  ([ADR-032](0032-free-tier-throughput.md)).
- `CF_PROVIDER_REQUESTS_PER_MINUTE` changes the number, for example for a paid tier. `0` switches the
  wait off.

## Consequences

- A step can wait about a minute for its turn, and longer if many requests wait. The wait counts for the
  time limit of the run.
- The count is that of one process. A second server or a script with the same key is not counted, so
  Google can still refuse a request. It is then tried again.
