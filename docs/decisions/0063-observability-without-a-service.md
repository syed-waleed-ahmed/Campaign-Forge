# ADR-063: Runs are observed through their record and the log

- **Status:** accepted, changed by [ADR-082](0082-command-line-run-lock.md)
- **Date:** 2026-12-29

## Context

To find out why a run was slow, expensive or broken, a person had to read a JSON file. OpenTelemetry has
names for model calls, but on 2026-12-29 all of them were still in development.

## Decision

- The events in the record of a run are the only source. The log and the pages of a run both read them,
  so they cannot disagree. There is no second store and no exporter.
- `CF_LOG_FORMAT=json` writes each event and each API request as one JSON object in a line. A model call
  uses the names of the OpenTelemetry conventions where one fits.
- The server makes an id for each request. It is in the answer and in every log line, also of the run
  that the request starts. An id from a client is ignored, because a stranger's text does not belong in a
  log.
- The page Settings only shows how the server is set. A page that writes keys would be a way to change
  them from a browser.
- A person can pause a run. The engine then starts no further step and keeps what is running.

## Consequences

- A log collector can count, group and alert without code in this project.
- A record keeps its last 500 events. The log has all of them.
- There are no traces across services. The program is one process.
- [ADR-082](0082-command-line-run-lock.md) gives "interrupted" one meaning, also for runs of the command
  line.
