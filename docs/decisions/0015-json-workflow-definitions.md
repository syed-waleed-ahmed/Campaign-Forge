# ADR-015: Workflow definitions in JSON

- **Status:** accepted
- **Date:** 2026-11-10

## Context

Users can define workflows of their own. A definition needs a format that a program can write and check.

## Decision

- The built-in workflows are Python code.
- A workflow of a user is JSON, validated by Pydantic and by the same rules as a built-in one.
- The core has no YAML parser.

## Consequences

- There is no extra dependency and only one way to read a definition.
- A person who writes a definition by hand writes JSON. `campaign-forge workflows validate` checks a
  file.
- The API stores definitions ([ADR-053](0053-stored-custom-workflows.md)).
