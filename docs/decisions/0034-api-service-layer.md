# ADR-034: API with a service layer, one tenant for each key, closed by default

- **Status:** accepted, changed by [ADR-043](0043-campaign-api-and-browser-sessions.md) and
  [ADR-053](0053-stored-custom-workflows.md)
- **Date:** 2026-11-11

## Context

The program needed an HTTP API. The web app already started and followed runs in the background, and the
API needed the same.

## Decision

- **One service layer.** `campaign_forge.services` holds what an application does. A test limits what the
  API may import to this layer and to plain types, so no business logic can live in the API.
- **Closed by default.** A request needs the header `X-API-Key` with one of the keys in `CF_API_KEYS`,
  which are compared in constant time. Without configured keys every request gets 401. Only `/health` is
  open.
- **One tenant for each key.** The tenant is derived from a hash of the key.
- **Limits.** Requests and starts of runs are counted for each key and minute (120 and 10 by default),
  and a process executes at most 4 runs at once.
- **One shape for errors.** Messages are redacted, and an unexpected error gives no detail.
- **Docker.** The image runs as an unprivileged user and has a health check, and `compose.yaml` binds it
  to this computer. CI builds and tests it.
- **The schema is published.** A script writes `docs/openapi.json`, and a test fails when it is out of
  date.

## Consequences

- The API is one process: the limits are in its memory, and a restart resets them.
- A restart interrupts a run. Its finished steps are saved, and it can be resumed.
- [ADR-043](0043-campaign-api-and-browser-sessions.md) adds sessions for browsers,
  [ADR-053](0053-stored-custom-workflows.md) stores custom workflows, and
  [ADR-073](0073-team-workspace-and-roles.md) adds people with roles. On one's own computer,
  `campaign-forge serve` signs the browser in without a key.
