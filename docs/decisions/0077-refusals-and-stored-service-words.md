# ADR-077: A refusal names who was first, and stored words of a service have no address

- **Status:** accepted
- **Date:** 2026-12-31

## Context

In a team, the second person who changes or sends something gets a refusal. Some of these did not say who
was first, and one could name the wrong person. Also, [ADR-070](0070-buffer-and-brevo-drafts.md) kept the
address of the server in the stored answers of a service for somebody who had the server alone. A key or
a team that was added later could read it there.

## Decision

- **The name is on the row.** A campaign, a fact, a source, an audience and a brand keep the name of the
  member whose change gave them their revision. It is written with that change, and the refusal reads it
  from there.
- **A delivery already has the name of its sender.** The refusal to send something twice says "<name>
  sent it".
- **The name is only in the message.** No model of the API has a field for it.
- **Stored words of a service have no IP address.** `[address]` takes its place, whoever uses the server
  at that moment. An answer that is not stored still shows it to somebody who has the server alone,
  because this person has to allow the address at the service.

## Consequences

- A change with an API key or by the user of the computer has no name, and the refusal names nobody.
- A name stays on a row until its next change, also after the member was removed.
- Some refusals still name nobody, such as the one for a source that was removed in the meantime.
- The first start with an older database writes a copy and adds the columns
  ([ADR-042](0042-numbered-migrations.md)).
