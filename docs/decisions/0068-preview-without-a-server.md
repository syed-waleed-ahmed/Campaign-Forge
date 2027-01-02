# ADR-068: The preview is the app on a recording, without a server

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Somebody who looks at the project wants to see the app before installing it. Free hosts for a server
sleep and lose their disk, and a public server would hold what strangers type. A static host such as
GitHub Pages has none of these problems and cannot run Python.

## Decision

- **The preview has the pages of the app and no copy of them.** All requests of the app go through one
  layer that can be replaced. The preview puts a recording in its place, and nothing in `web/src` knows
  about it.
- **The recording comes from the real server.** `scripts/record_preview.py` takes it through a sample
  campaign with the offline demo, and stores the answer to every GET request of the API. The clock and
  the ids are fixed.
- **The sample says that it is one.** Its texts and its results are written for it, and the page says so.
- **A visitor can edit, restore, approve and compare.** This only stores what the visitor did, in memory.
  The notes and checks are recorded, and no rule of the server is written again in TypeScript, so new
  words are not checked. The page says so.
- **Everything else is for reading.** A page that is not in the list of the preview has no buttons, so a
  new page is safe without extra work.
- **The policy of the page allows no request.** There are no cookies.

## Consequences

- A test compares every recorded answer with the schema of the API, and fails when a GET request has
  none. One command records it again.
- The recording is about 500 KB in the repository.
- What needs a model or another program is not there: generating, changes on request, the assistant, and
  sending.
- Publishing is a workflow that a person starts.

## Alternatives

- *A service worker that answers the API.* The first visit has to install it, private windows can refuse
  it, and an old one can stay after an update.
- *Python in the browser.* It would run the real rules, and needs many megabytes and a policy that allows
  compiling code.
- *Keeping the changes in the browser's storage.* It needs a way to reset them, for a visit of a few
  minutes.
