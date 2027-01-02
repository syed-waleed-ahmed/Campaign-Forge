# ADR-081: The doubts of the critic are shown at the approval, and block nothing

- **Status:** accepted
- **Date:** 2026-12-31

## Context

A text whose score stays below the threshold after its revision is kept
([ADR-022](0022-engine-semantics.md)). On 2026-12-31 the ads of a live campaign scored 0.60 with a
threshold of 0.70. Only the page of the run said so, so a person could approve them without knowing.

## Decision

- The list of texts marks a text that the critic had doubts about. Where the text is approved, the page
  names the score and the threshold and links to the review.
- It is not a rule of the launch check, and the text can be approved. The critic is a model, and the
  person decides.
- A version that a person wrote has no verdict, because no critic read it.

## Consequences

- The API has `critic_passed` with each text of a campaign, and `critic` with a single text.
- The verdict is stored with the version. The score and the link come from the record of the run. Without
  it, the page says only that the score was below the threshold.
- [ADR-067](0067-counting-what-people-change.md) counts how often the critic and the person agree.
