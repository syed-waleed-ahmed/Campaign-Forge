# ADR-022: Engine rules that the design left open

- **Status:** accepted, changed by [ADR-040](0040-revision-starts-from-its-draft.md) and
  [ADR-059](0059-critic-on-another-model.md)
- **Date:** 2026-11-10

## Context

The design of the engine did not settle several details that matter for correct results and for honest
reports.

## Decision

- **Order and data are two things.** `after` only waits until the named steps have ended, whatever their
  result. An input is a dependency: if the source of a required input did not succeed, the step is
  skipped. An optional input from such a source is left out.
- **Every admitted call counts**, also one that the provider refused, because it used capacity of the
  provider.
- **A loop must end.** If the score of a text is still below the threshold after the last revision, the
  text is accepted with a note and its score.
- **Limits pause a run and do not fail it.** A used-up quota, a rate limit that is too long to wait for,
  and a used-up budget of the run put the step back to pending. Finished steps are kept. Each resume gets
  a new budget.
- **A failed run can be retried or cancelled.**
- **A step that exceeds its time limit is abandoned.** Its thread stops at its next model call.

## Consequences

- [ADR-040](0040-revision-starts-from-its-draft.md) keeps the version with the best score, and not the
  last one.
- [ADR-059](0059-critic-on-another-model.md) keeps the text when the critic gives no usable answer.
- [ADR-063](0063-observability-without-a-service.md) lets a person pause a run in the same way.
- The [architecture](../ARCHITECTURE.md#orchestration-engine) describes the engine, and
  [which changes of state are allowed](../ARCHITECTURE.md#run-lifecycle).
