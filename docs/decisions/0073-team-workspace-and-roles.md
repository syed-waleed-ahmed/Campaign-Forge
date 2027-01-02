# ADR-073: A team shares one workspace, with roles and passwords

- **Status:** accepted, changed by [ADR-077](0077-refusals-and-stored-service-words.md),
  [ADR-078](0078-tailscale-funnel.md) and [ADR-080](0080-deleting-a-run-record.md)
- **Date:** 2026-12-30

## Context

Everything that is stored has a tenant: the user of the computer, or an API key. A team could only pass
one key around, so nobody knew who approved a text, and everybody could send it.

## Decision

**Workspace and people**

- A workspace is the data of one tenant, as it was. A member is added beside it, with a role. No stored
  row changes.
- The name of the person who acts is part of the scope, so an entry in the log cannot forget it. It goes
  to no model and to no other service.
- The program works without members as before. The first owner is made with
  `campaign-forge members add-owner`.

**Roles**

| Role | Can also |
| --- | --- |
| Viewer | read and download everything |
| Editor | write, generate, import, ask the assistant, archive |
| Approver | approve, change the state of a campaign, send |
| Owner | delete for good, manage the members |

- The user of the computer can do everything. An API key can do everything except managing members, so
  that a person who leaves cannot make a second account with it.
- **One table has the permission of every endpoint.** An endpoint without a line is refused, and a test
  names it. The role is read with every request, so a change counts at once.

**Signing in**

- A person gets a link that works once, for three days, and chooses a password. The program sends no
  email. The database has only a hash of the link.
- A password has at least 15 characters and is stored with scrypt (N=2^15, r=8, p=3). Two are computed at
  a time and eight wait.
- A wrong password and an unknown address get the same answer.
- Ten attempts for one account in 15 minutes, and 20 a minute from one client address. The wait ends by
  itself, and a new link works all the time.
- The last owner who can sign in cannot be removed.

**Limits**

- A team counts as one user of the server for everything that protects the server: starts of runs,
  requests to services and deliveries. Only the requests in a minute are counted for each member.

## Consequences

- Somebody who knows a person's address can keep this person from signing in for as long as they go on. A
  new link is the way around it.
- An address belongs to one member on a server, and an owner of another workspace learns that it is
  taken.
- The name of a removed person stays in the log and in the texts.
- A backup has the members, without passwords and links. After a restore everybody needs a new link.

## Alternatives

- *`org_id` for the workspace and `user_id` for the author.* `user_id` is part of primary keys and of
  every query, so all tables would have to be written again. One forgotten query would hide a colleague's
  work or show a stranger's.
- *A permission in the code of each endpoint.* A forgotten line would be an open door.
- *One person in several workspaces.* The sign-in would have to ask which one.
- *A switch in the settings.* A setting without an owner would lock everybody out.
