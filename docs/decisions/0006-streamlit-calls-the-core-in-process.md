# ADR-006: Streamlit calls the core in its own process

- **Status:** superseded by [ADR-076](0076-one-app.md)
- **Date:** 2026-11-10

## Context

The web app of version 2.0 was a Streamlit app on Streamlit's free hosting, which runs one process for
each app.

## Decision

The Streamlit app imported the library directly. The HTTP API was a separate, optional service. Both used
the same core, and neither had business logic of its own.

## Consequences

[ADR-076](0076-one-app.md) removed the Streamlit app. What stays is the rule that the API has no business
logic ([ADR-034](0034-api-service-layer.md)), and FastAPI serves the one app that is left.
