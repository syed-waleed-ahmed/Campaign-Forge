# ADR-003: One OpenAI-compatible provider plus vendor profiles

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Groq, Google Gemini, Mistral and Cloudflare Workers AI all offer an address that follows the chat API of
OpenAI ([free-tier policy](../FREE_TIER_POLICY.md)). Version 1 already had a tested client for it.

## Decision

- One class, `OpenAICompatibleProvider`, talks to every vendor.
- The differences between vendors are data in a `ProviderProfile`: address, name of the key, models,
  support for JSON, limits, the patterns that tell a quota from a rate limit, whether there is a free
  tier, and a notice about the use of data.
- A vendor's own library is added only if its compatible address lacks a feature that is needed, and only
  with a new decision record.

## Consequences

- There is one transport to test and no dependency for each vendor.
- A peculiarity of a vendor is handled in its profile and covered by tests of the provider.
- A profile has default models only where they are known to work: Groq and Gemini. For Mistral,
  Cloudflare and OpenAI the user names a model.
- An address that no profile knows gets a profile of its own. Its cost is unknown, so it counts as not
  free ([ADR-010](0010-free-only-and-no-silent-substitution.md)).
