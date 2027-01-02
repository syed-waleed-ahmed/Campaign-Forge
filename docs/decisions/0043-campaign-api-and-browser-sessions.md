# ADR-043: `/api/v2` for campaigns, and browser sessions

- **Status:** accepted, changed by [ADR-073](0073-team-workspace-and-roles.md)
- **Date:** 2026-12-29

## Context

The campaign app needs an API for drafts, plans, versions and exports. In `/api/v1`, "campaigns" means
something else: it starts a run. A browser app must also not keep an API key where a script can read it.

## Decision

- Campaigns have `/api/v2`. `/api/v1` stays as the API for starting and reading runs, and is not
  deprecated.
- **A browser exchanges its key for a session.** The cookie is `HttpOnly` and `SameSite=Strict`, `Secure`
  over HTTPS, and lasts 7 days. The database has only a hash of its token. A session ends when its key is
  removed from the configuration.
- The key is sent in a header, so the one gate that checks keys before a body is read also checks this
  request.
- **Every change with the cookie needs the header `X-CF-Client`.** Another site cannot send it without a
  permission that this server never gives.
- The cookie works only below `/api/v2`.
- **A browser has five times the request limit of a key**, because one page takes about five requests.
  The two are counted apart.
- **On one's own computer there is no key.** `campaign-forge serve` listens on 127.0.0.1 and prints a
  link that signs in one browser, once. Its token is in the fragment of the address, which a browser does
  not send, so no log has it.

## Consequences

- Two versions of the API exist side by side, in one schema ([API](../API.md)).
- A script should use a key. With a cookie and without the header it gets 403.
- Sessions survive a restart of the server.
- [ADR-073](0073-team-workspace-and-roles.md) adds sessions for members who sign in with a password.
