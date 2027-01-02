# ADR-044: A React app for campaigns

- **Status:** accepted, changed by [ADR-076](0076-one-app.md)
- **Date:** 2026-12-29

## Context

Streamlit runs its script again on every interaction. An editor with unsaved text, versions side by side,
a warning before leaving and an address for every page work against that.

## Decision

- Campaigns get an app of their own in `web/`: React, TypeScript, Vite, React Router and TanStack Query,
  with plain CSS. There is no library for components, charts or state.
- FastAPI serves the built app from the address of the API. There is one process, no CORS, and a policy
  that allows scripts, styles and requests of this address only.
- The types of the API are generated from `docs/openapi.json`, and the lint step fails when they are out
  of date.
- The app has no rules of its own. Limits and states come from the server, which checks every save again.
- The build is not in the repository. Without it the server says what is missing, and the API works.

## Consequences

- The project has a second language, with lint, type, component and browser tests in CI.
- Whoever installs from source needs Node.js for the app. The Docker image contains it
  ([ADR-065](0065-python-3-11-image-and-backups.md)).
- The Streamlit app stayed beside it as the public demo, until [ADR-076](0076-one-app.md) removed it.
