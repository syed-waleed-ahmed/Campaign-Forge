# ADR-065: Python 3.11, one image with the app, and backups in one file

- **Status:** accepted
- **Date:** 2026-12-29

## Context

On 2026-12-29 the newest FastAPI, Starlette and Uvicorn needed Python 3.11, so an older Python got
releases without fixes. The Docker image had no campaign app. Somebody who wanted to keep their data had
to know three places, and could not copy the database safely while the server ran.

## Decision

- The oldest Python version is 3.11. This supersedes [ADR-016](0016-python-3-10-floor.md).
- The image is built in two steps. Node.js builds the app, and the second image takes only the result. It
  serves the app and the API on one port, and everything that is stored is on one volume.
- A wheel contains the app if it was built before. Building it inside `pip install` was rejected, because
  Node.js would be a hidden requirement.
- `campaign-forge backup` writes the database, the runs and the saved briefs into one ZIP file with sizes
  and hashes. It works while the server runs.
- The copy has no browser sessions, no configured key in any text, and no space of deleted rows.
- `campaign-forge restore` checks everything first, refuses while another program uses the database, and
  renames what is there. It never merges two sets of data.

## Consequences

- A backup needs free disk space for a copy of the database, and a restore for a second set of the data.
- The file is not encrypted.
- A newer version can restore the backup of an older one, and not the other way round.
