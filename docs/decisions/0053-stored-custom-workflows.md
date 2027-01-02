# ADR-053: Custom workflows are stored, and checked again when they are read

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Workflows that a user defined through the API lived in the memory of the process, so a restart lost them.

## Decision

- They are stored in the memory database by tenant and id, without configured secrets.
- **A definition is checked each time it is read**, because its validity depends on the agents that are
  installed today. One that is not valid is left out of the list, and the header `X-Invalid-Workflows`
  names it. It stays stored, so it is back when a missing plugin is back.
- If a later version brings a built-in workflow with the same id, the built-in one wins, and the other is
  reported as not valid.
- `DELETE /api/v1/workflows/{id}` removes one. A tenant can have 50.

## Consequences

- `campaign-forge memory forget` deletes the workflows of the local user too.
- A run keeps a copy of its definition, so it can go on after the workflow was changed or deleted.
