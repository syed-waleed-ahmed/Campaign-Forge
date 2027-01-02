# ADR-007: A small core, with heavy dependencies in extras

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Somebody who uses the library or the command line should not install a web server or the library of a
vendor.

## Decision

- The core keeps the five dependencies of version 1, plus those that it cannot work without.
- Everything else is an optional extra.
- Each dependency has a reason in the [technology stack](../TECH_STACK.md) before it is added.

## Consequences

- The core has seven dependencies: `openai`, `pydantic`, `pydantic-settings`, `tenacity`, `rich`, `httpx`
  and `markdown-it-py`.
- The extras are `api` for the server and `google` for Google Analytics
  ([ADR-074](0074-results-from-google-analytics.md)), plus `dev` for the tools of a contributor. Extras
  for a user interface, a database, research and tracing were planned and are not there: the user
  interface went with [ADR-076](0076-one-app.md), the database and the research need no package, and
  tracing was decided against ([ADR-063](0063-observability-without-a-service.md)).
- A test checks that only the API imports FastAPI, Starlette and Uvicorn.
