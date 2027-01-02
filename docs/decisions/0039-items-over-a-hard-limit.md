# ADR-039: Items over a hard limit are left out when the repair fails

- **Status:** accepted
- **Date:** 2026-12-24

## Context

One headline of 31 characters, where Google allows 30, refused a whole set of ads. When the one repair
did not shorten it, every ad was lost.

## Decision

- The first answer is still refused as a whole, and the model is asked to shorten what is too long.
- When no repair is left, the items that fit are kept. The others are listed in `left_out` with the
  reason. This holds for ads, social posts and repurposed texts.
- At least 2 ads, 3 posts or 3 repurposed texts must be left. With fewer, the step fails.
- Only code writes `left_out`.

## Consequences

- No text over a hard limit is delivered. The report or the text lists what is missing, so a person can
  shorten it.
- A platform can end up without an ad.
- Emails are not affected: their limits are recommendations, and a sequence with a missing email makes no
  sense.
- [ADR-058](0058-brief-options-and-claim-rules.md) uses the same rule for a text that is for a channel
  nobody asked for.
