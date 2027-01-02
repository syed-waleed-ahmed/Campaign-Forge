# ADR-024: Run storage and exit codes of the command line

- **Status:** accepted
- **Date:** 2026-11-10

## Context

A run can pause or wait for an approval. It has to outlive the command that started it, and a script has
to be able to tell these cases from a failure.

## Decision

- `campaign-forge execute` saves the run after every step: as a JSON file in `CF_RUNS_DIR` (default
  `outputs/runs`), or in SQLite with `CF_RUN_STORE=sqlite` ([ADR-031](0031-memory-on-sqlite.md)).
- The exit codes are `0` for completed, `1` for failed or cancelled, `2` for a mistake in the
  configuration or the input, and `3` for a run that is paused or waits for an approval.
- The commands `run` and `batch` of version 1 keep no history.

## Consequences

- `campaign-forge runs resume` and `runs approve` go on where a run stopped.
- A command also exits with `1` when another program is executing the run
  ([ADR-082](0082-command-line-run-lock.md)).
