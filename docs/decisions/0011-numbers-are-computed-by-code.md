# ADR-011: Numbers are computed by code

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Models make arithmetic mistakes that look like correct results.

## Decision

Code computes, and a model never does:

- the division of a budget and the share of each channel
- character counts and their limits
- dates and calendars
- sample sizes and comparisons of two texts
- ratios of performance data
- ICE scores (impact, confidence, ease) and their order
- measurements of a page for search engines
- the score of a review ([ADR-059](0059-critic-on-another-model.md))

A model gives ratings, proposals and explanations.

## Consequences

- The numbers in an output can be checked and tested.
- A field that code fills is ignored if a model writes into it.
