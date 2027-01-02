# ADR-051: A new run takes over the steps that still hold

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A full campaign is 14 model calls, and a free Groq project has 100 a day for each model. Every run
started from nothing, so one new email cost as much as a new campaign, although most of the work before
it did not depend on the change.

## Decision

- **A fingerprint is about content.** It covers the agent, its critic, the review settings, and what the
  inputs say. Ids, times and token counts are not in it.
- **An agent declares which fields of the brief it reads**, and the engine passes no others. A field that
  is read without being declared fails the step, so a wrong declaration cannot show an old text as
  current. An agent that declares nothing, such as a plugin, gets the whole brief.
- **A new run also compares the model, the temperature, the length of the answer and the research
  tools.** A person who changes the model wants to see what the new one writes. A resume does not compare
  them, because another provider is the usual way to go on after a used-up quota.
- **What is taken over is decided before the first step.** So the number of calls in the plan that a
  person approves is the number that is used. A step after one that runs always runs.
- **Not taken over** are results with parts that were left out
  ([ADR-039](0039-items-over-a-hard-limit.md)), simulated answers in a real run, and results that no
  longer meet their contract.
- **Later steps read a text as people left it.** After an edit, the plan shows that the texts made from
  it would be written again.
- **One text can be written again alone.** Before it run only the steps that no longer hold.
- **A text is outdated only if the brief changed in a field that it depends on**, through all the steps
  before it.

## Consequences

- Measured with the offline demo on a full campaign of 14 calls: another tone costs 8, other channels 6,
  one email 1, and no change 0. Another product, audience or goal costs all 14, because the research
  depends on them.
- A campaign looks at its last 10 runs, so going back to an earlier brief brings its texts back without a
  call.
- The version of a prompt has to be raised when its text changes. Otherwise a campaign keeps the texts of
  the old prompt.
- The brand ([ADR-055](0055-brands-and-audiences.md)) and the sources
  ([ADR-071](0071-campaign-sources.md)) of a campaign are inputs of this rule too.
- `/api/v1` and the command line start every run from nothing.
