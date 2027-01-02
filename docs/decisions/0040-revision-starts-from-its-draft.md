# ADR-040: A revision starts from its draft, and the best version wins

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A revision got the notes of the critic but not the text that they were about, so it was a new first
draft. The last version was kept even when it was worse: in a test, a draft with 0.50 was replaced by one
with 0.00. Emails were reviewed without their bodies, because the text for the critic left them out.

## Decision

- The text for the critic contains every field that a model wrote. A test checks that for every contract.
- A revision gets the reviewed version as `previous_draft`, up to 6,000 characters.
- The version with the best score is kept, together with its own review. With equal scores the later one
  wins.
- A critic that reads several texts gives each a fair share of its room, and is told where a text was
  cut.
- The word rules for risky claims run on every text that people publish. They are advice and cost no
  call.

## Consequences

- A revision uses more tokens for its prompt.
- [ADR-059](0059-critic-on-another-model.md) says what is kept when a review is missing.
