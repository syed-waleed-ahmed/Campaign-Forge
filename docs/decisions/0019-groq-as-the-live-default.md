# ADR-019: Groq as the default provider

- **Status:** accepted, changed by [ADR-076](0076-one-app.md)
- **Date:** 2026-11-10

## Context

The project brief named Gemini as the main provider. Google's terms, read on 2026-11-10, say that data of
the free tier is used to improve its products and can be read by people, and that an app offered to users
in the EEA, Switzerland or the United Kingdom may use only the paid services. A public demo is offered to
everybody.

## Decision

- Groq is the default provider. It needs no payment card, and no regional restriction was found.
- Gemini, Mistral and Cloudflare Workers AI are fully supported for a person's own installation and key.

## Consequences

- The reason was the public live mode of the Streamlit app. [ADR-076](0076-one-app.md) removed it, so no
  public instance calls a model. Groq stays the default.
- Whoever offers an installation with Gemini to others has to check Google's terms. The
  [free-tier policy](../FREE_TIER_POLICY.md) has the sources.
