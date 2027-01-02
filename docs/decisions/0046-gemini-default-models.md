# ADR-046: Default models at Gemini, with another model as critic

- **Status:** accepted, changed by [ADR-047](0047-fallback-during-an-outage.md)
- **Date:** 2026-12-29

## Context

Groq's free limit fell to 100 requests a day for each model, which is about four full campaigns. Gemini
worked, but the user had to name one model for every agent. On 2026-12-29 a new free project had 500
requests a day for each Flash-Lite model and 20 for each larger Flash model.

## Decision

- The writers and the report use `gemini-3.5-flash-lite`. The critic and the other checks use
  `gemini-3.1-flash-lite`. So no model reviews its own text, and the calls are spread over two daily
  quotas.
- The larger Flash models are not used by default: 20 requests are less than one campaign. If a user
  chooses one, it is asked for its lowest level of reasoning.
- A fallback provider without a key is skipped with a warning.

## Consequences

- `CF_PROVIDER=gemini` needs only `GEMINI_API_KEY`.
- Google's free models are sometimes overloaded (HTTP 503). In three live runs on 2026-12-29 a second try
  solved it each time. [ADR-047](0047-fallback-during-an-outage.md) lets a fallback answer when it does
  not.
- Groq stays the default because of Google's terms ([ADR-019](0019-groq-as-the-live-default.md)).
- Names of models and limits change. `scripts/provider_smoke.py --live` asks every default model one
  question, and the [free-tier policy](../FREE_TIER_POLICY.md) has the current numbers.
