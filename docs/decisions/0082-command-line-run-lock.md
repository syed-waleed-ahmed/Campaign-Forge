# ADR-082: The command line takes the lock of a run too

- **Status:** accepted
- **Date:** 2027-01-01

## Context

A server holds a lock while it executes a run ([ADR-052](0052-light-polling-and-a-run-lock.md)), and the
command line held none. So a server could not tell a run that a command worked on from one whose program
had died. Measured while a command worked on a run of four calls: a resume in the app was accepted and
the run took seven calls, a cancel was accepted and the run completed, and a deleted record was written
again. The other way round, a command could change a run that a server was executing.

## Decision

- `execute`, `runs resume`, `runs approve`, `runs cancel` and a live `bench` hold the lock of a run as
  long as they work on it, also while they wait for a provider. If another program holds it, the command
  changes nothing and exits with `1`.
- "Interrupted" has one meaning: the program that executed the run has stopped. The app resumes such a
  run without a question.
- If the lock cannot be made, for example without the right to write in its folder, the command logs a
  warning and goes on.

## Consequences

- The app shows a run of the command line as running, with its finished steps, and cannot resume, cancel
  or delete it. It is stopped where it was started.
- `campaign-forge restore` refuses while a command executes a run.
- A Python program that calls `WorkflowEngine` itself takes no lock.
- The commands `run` and `batch` and an offline `bench` keep their runs in memory and need none.
