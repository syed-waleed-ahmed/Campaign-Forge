# ADR-016: Python 3.10 as the oldest version

- **Status:** superseded by [ADR-065](0065-python-3-11-image-and-backups.md)
- **Date:** 2026-11-10

## Context

The environment of version 1 and its checks used Python 3.10, and the free host of the Streamlit app
supported it.

## Decision

The package required Python 3.10 or newer, and the checks also ran on 3.13.

## Consequences

By the end of December 2026 the newest FastAPI, Starlette and Uvicorn needed Python 3.11, so 3.10 would
have got releases without fixes. [ADR-065](0065-python-3-11-image-and-backups.md) raised the floor to
3.11.
