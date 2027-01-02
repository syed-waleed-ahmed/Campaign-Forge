# ADR-052: A light request follows a run, and a file lock says who executes it

- **Status:** accepted, changed by [ADR-082](0082-command-line-run-lock.md)
- **Date:** 2026-12-29

## Context

The app read the whole campaign every 1.5 seconds while a run executed, to learn that nothing had
changed. A second server on the same data saw a run that was going on as interrupted and offered to
resume it, which would have paid for its steps twice.

## Decision

- **A light request.** `GET /api/v2/campaigns/{id}/run` answers with the last run alone: its state, its
  steps, and the names of the finished texts. The app asks every 2 seconds, only while a run executes and
  the page is visible, and reads the campaign again when one more text is finished.
- **A lock on a file.** The process that executes a run holds a lock on
  `<memory database>.running/<run id>.lock`. The operating system ends the lock with the process. A run
  that is recorded as running and whose lock is free was therefore interrupted, and a resume takes the
  lock first.

## Consequences

- Measured with a run of 54 seconds: 63 kB instead of 95 kB, and 229 database statements instead of 424.
  The answer is 1.5 kB.
- A finished text appears after one second on average, and two at most.
- Only the process that executes a run can pause or cancel it. Another one answers 409 and says so.
- The folder must be on a file system that supports locks. SQLite needs the same.
- [ADR-082](0082-command-line-run-lock.md) makes the command line take the lock too.

## Alternatives

- *Server-sent events.* They would show a text about a second earlier. They need a limit on open streams,
  a heartbeat, a bridge from the threads of the engine, a way to send again what was missed, and this
  same request as a fallback. Texts that appear word by word would be a reason to look again.
- *A heartbeat in the database.* It has to be written all the time, and an interruption is known only
  after a time limit.
