# ADR-054: Managing campaigns: paging, copies, an archive and deletion

- **Status:** accepted
- **Date:** 2026-12-29

## Context

With more than a page of campaigns a person has to search, filter and sort, and must not miss one that
changed meanwhile. Several parts of the program store something for a campaign, so a deletion can easily
forget a table.

## Decision

- **The server searches, filters and sorts.** A page starts after the last campaign of the page before,
  and not at a number. The next page begins with the campaigns that changed since and would otherwise be
  missed. So every campaign comes at least once, and the later copy is the right one.
- **A copy shares no row with its source.** It is a new draft with the settings, the facts, the sources
  and, if wanted, the newest texts as version 1. It does not take the dates, targets, results, approvals,
  marks, log, conversation or deliveries, because a person decided them about the other campaign.
- **The archive only hides.** The campaign keeps working, and its approved texts can still be sent.
- **Deleting is complete.** With a campaign go its texts, all versions, results, conversation and waiting
  deliveries, and the records of its runs, because they contain the brief and the texts.
- **Every table is registered in one list.** A test fails for a table that belongs to a campaign or a
  tenant and is not in it.
- The runs are deleted first and the campaign last. If the program stops in between, the deletion can be
  repeated.
- A deletion is refused while a run executes, also in another process
  ([ADR-052](0052-light-polling-and-a-run-lock.md)).

## Consequences

- A page can have more campaigns than its limit, and a client joins them by id.
- There is no undo for a deletion. The archive is the way to put something away.
- The first run of a copy takes nothing over and costs the full number of calls.
- Only an owner can delete a campaign in a team ([ADR-073](0073-team-workspace-and-roles.md)).
