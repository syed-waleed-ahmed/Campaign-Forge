# ADR-018: Studios are templates over shared views

- **Status:** superseded by [ADR-076](0076-one-app.md)
- **Date:** 2026-11-10

## Context

The project brief listed 16 pages for the web app. Seven of them were "studios" that differed only in the
workflow that they started.

## Decision

The Streamlit app kept all 16 entries in its navigation. The studios were thin pages that chose a
workflow and showed the same views.

## Consequences

[ADR-076](0076-one-app.md) removed the Streamlit app. The campaign app has no studios: a campaign has a
type, and the type decides the workflow ([ADR-072](0072-suggested-campaign-type.md)).
