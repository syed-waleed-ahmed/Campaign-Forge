# ADR-036: Evaluation Lab with baselines, and no invented data

- **Status:** accepted
- **Date:** 2026-11-11

## Context

The second wave of agents deals with scores, sample sizes, marketing figures and search volumes, and with
things that a model likes to invent, such as testimonials. An evaluation must not be invented or
estimated either.

## Decision

- **No invented data.** Testimonials and statistics on a landing page are placeholders. Search volumes
  come only from a file of the user. The performance analyst refuses to work without measured data. A
  warning about a text has to quote the text.
- **Only code decides** what [ADR-011](0011-numbers-are-computed-by-code.md) gives to code, also when a
  stored artifact is read again.
- **The Evaluation Lab** (`campaign-forge bench`) sends a dataset through a workflow and applies the same
  checks as the critic.
- **A report says what it is**: date, simulated or live, provider and models.
- **A baseline holds the stable numbers**: the share of cases that pass, the calls and the tokens of a
  case, and the cases that fail. Calls and tokens may grow by 20%. Times are not compared.
- The datasets and the offline baselines are part of the package. CI compares three of them.

## Consequences

- An agent without the data that it needs says so.
- A change of a prompt or a workflow can fail the comparison in CI. Then a person checks the difference
  and saves a new baseline.
- The offline runs show that the workflows are intact. They say nothing about the quality of a real
  model. The [benchmarks](../BENCHMARKS.md) have the live runs.
