# ADR-037: Public live mode of the Streamlit app

- **Status:** superseded by [ADR-076](0076-one-app.md)
- **Date:** 2026-11-11

## Context

The public demo was to offer real model calls, without exposing the keys of the owner or keeping the key
of a visitor.

## Decision

A visitor could use the key of the owner or a key of their own at Groq. A live session read no setting of
the server, had limits for each run, session and day (25 calls and 30,000 tokens for a run), and kept the
key in memory only.

## Consequences

[ADR-076](0076-one-app.md) removed the live mode: no public instance holds a key. Two rules stay: every
recorded message is redacted, and `isolated_settings` builds settings that read nothing from the
environment.
