# ADR-050: One form for every text, with limits and notes from the server

- **Status:** accepted
- **Date:** 2026-12-29

## Context

There are ten kinds of texts, with lists in lists, limits that depend on the platform of an ad, and
values that code computes. Ten editors would repeat the same work, and a form that is drawn from a JSON
Schema reads like a database table.

## Decision

- **One form, described for each kind.** A table in the app has the fields, their names and their order,
  and no rules. A test compares it with the contracts.
- **The limits come from the contracts** and are sent with the text. The app counts while a person types,
  and the server checks every save.
- **The server checks a draft.** The app asks after a pause of 0.6 seconds. The request calls no model
  and stores nothing. A copy of the rules in TypeScript would answer faster, and would be wrong after the
  next change of a rule.
- **Nothing moves under the hands of the person who types.**
- **What code computes is read only.**
- **A preview is there only if it shows something that the form does not**, such as where a text is cut
  off. It has no logo and no likes, and does not copy a platform.
- **A person may write real proof.** The rule that a quote or a figure stays a placeholder holds for a
  model only.

## Consequences

- Where a feed folds a text depends on the device. The app uses the common limits
  ([ADR-027](0027-platform-character-limits.md)).
- A new kind of text needs its fields in that table. Until then it can be read, compared and restored,
  but not edited.
- A long edit costs one small request for each pause, which counts for the limit of requests.
