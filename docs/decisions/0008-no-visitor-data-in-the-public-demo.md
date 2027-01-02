# ADR-008: No visitor data on a server in the public demo

- **Status:** accepted, changed by [ADR-068](0068-preview-without-a-server.md) and
  [ADR-076](0076-one-app.md)
- **Date:** 2026-11-10

## Context

A public demo holds what strangers type. Storing it creates duties under privacy law, some free model
providers use prompts to improve their products, and the disk of a free host does not last.

## Decision

The public demo keeps its state in the browser session only. Storage on disk is for an installation on
one's own computer or server.

## Consequences

- The demo was the Streamlit app. Today it is the preview of the campaign app, which has no server at
  all: a reload removes what a visitor changed ([ADR-068](0068-preview-without-a-server.md),
  [ADR-076](0076-one-app.md)).
- Nothing of a visitor is stored, so there is nothing to delete.
