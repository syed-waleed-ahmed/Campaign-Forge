# ADR-072: A model suggests the type of a campaign, and a person chooses it

- **Status:** accepted
- **Date:** 2026-12-30

## Context

The first question of a new campaign is its type, and there are ten. The planner that asks a model
([ADR-002](0002-deterministic-workflow-graph.md)) can propose one from a brief, but only the command line
used it.

## Decision

- The page of the brief has the button "Suggest a type". The answer is a type, the optional steps that
  the brief does not need, and the reason. It changes nothing until a person presses "Use this".
- The planner is an agent of the library, and the command line and the app use the same prompt. It is
  told only which workflows and which optional steps there are.
- A suggestion is a run with one step, with the limits of every run. It usually costs one call, and three
  at most.
- The brief must be complete, because half a brief would cost a call and give a guess.
- Code checks the answer. A type that was not offered is no suggestion, and nothing is put in its place.
  In the command line the rules decide then, because something has to run.
- The offline demo does not read a brief, so it gives no suggestion.

## Consequences

- `campaign-forge plan` and `execute auto` propose only workflows that need nothing more than a brief.
- The page keeps a suggestion only while it is open.
- How often a suggestion is good was not measured.

## Alternatives

- *A suggestion that comes by itself* when the brief is complete. It would use a call of the free quota
  that nobody asked for.
- *Choosing the type for the person.* A wrong type costs about 18 calls, and only the person knows which
  texts they need.
- *A rule by channel.* Channels do not say whether somebody needs a landing page or a full campaign.
