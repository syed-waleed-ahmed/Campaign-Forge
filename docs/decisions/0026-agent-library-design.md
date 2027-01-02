# ADR-026: Design of the agent library

- **Status:** accepted, changed by [ADR-059](0059-critic-on-another-model.md)
- **Date:** 2026-11-10

## Context

The agents have to give output that can be trusted and checked, with small models and few tokens a
minute.

## Decision

- **Contracts hold the rules.** Every agent returns a Pydantic model whose validators check counts,
  limits and dates. A violation goes back to the model for one repair.
- **Later steps read digests.** An artifact reaches the next prompt as a short summary and not as its
  full JSON.
- **The critic starts with the checks by code.** A critical failure there caps the score at 0.40,
  whatever the model says.
- **The report does not repeat the texts.** A model writes the narrative. Code adds the exact
  deliverables, the assumptions of the models, and what was not produced.
- **`full-campaign` is the default workflow.** It reviews the core copy and the ads with a threshold of
  0.70 and one revision. Ads, social posts, emails and visuals are optional steps, so one that fails does
  not lose the campaign.
- **The offline demo is labelled.** With `CF_PROVIDER=fake`, every agent gets a deterministic answer, and
  the output is marked as simulated.

## Consequences

- The output can be checked, and the workflows can be tested without a key.
- The model of the critic first gave scores from 1 to 5. [ADR-059](0059-critic-on-another-model.md)
  replaced them with yes/no questions, and code computes the score.
- A report can be incomplete. It says what is missing.
