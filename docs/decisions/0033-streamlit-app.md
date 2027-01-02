# ADR-033: The Streamlit app

- **Status:** superseded by [ADR-076](0076-one-app.md)
- **Date:** 2026-11-10

## Context

Version 2.0 added a web app. The public demo could store nothing on the server
([ADR-008](0008-no-visitor-data-in-the-public-demo.md)), and the app could not run anything that the user
had not approved.

## Decision

The app was a module of the package, with its logic in plain Python that could be tested without
Streamlit. It showed a plan and started only after an approval. A public mode used the offline demo with
memory for one browser session, and a local mode used the configured provider.

## Consequences

[ADR-076](0076-one-app.md) removed the app. Two rules stay: reasoning that a model writes is removed from
its answer before the answer is parsed or stored, and the text of a model becomes HTML without raw HTML.
