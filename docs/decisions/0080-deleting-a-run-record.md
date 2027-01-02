# ADR-080: An owner can delete the record of a run without a campaign

- **Status:** accepted, changed by [ADR-082](0082-command-line-run-lock.md)
- **Date:** 2026-12-31

## Context

The record of a campaign's run is deleted with the campaign. A run without a campaign had no such moment:
a suggested type ([ADR-072](0072-suggested-campaign-type.md)), a drafted brand, or a run of the command
line or of `/api/v1`. Its record stayed for good.

## Decision

- `DELETE /api/v2/runs/{id}` deletes the record of a run and its entry in the history, if the run belongs
  to no campaign and is not executing. The page of the run asks first.
- It needs the permission to delete, which an owner, the user of the computer and an API key have
  ([ADR-073](0073-team-workspace-and-roles.md)).
- The record of a campaign's run cannot be deleted alone. The texts of the campaign name the run that
  wrote them, and a text reads the score of its review from there
  ([ADR-081](0081-critic-doubts-at-approval.md)).

## Consequences

- There is no undo. The record says what a model was asked and what that cost.
- A suggestion or a drafted brand whose record is deleted cannot be read any more.
- There is no deletion of many runs at once.
- [ADR-082](0082-command-line-run-lock.md) makes a run that the command line executes visible to the
  server, so its record cannot be deleted meanwhile.
