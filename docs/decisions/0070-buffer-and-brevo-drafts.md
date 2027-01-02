# ADR-070: Approved posts go to Buffer and approved emails to Brevo, as drafts

- **Status:** accepted, changed by [ADR-077](0077-refusals-and-stored-service-words.md)
- **Date:** 2026-12-30

## Context

The webhook ([ADR-064](0064-signed-webhook.md)) helps only people who run a receiver. Two services with a
free plan and a public API cover most of the rest: Buffer reaches the social networks, and Brevo sends
emails.

## Decision

**What the program may do there**

- A post or an email arrives as a draft. A person can also schedule a post for its day. Nothing is
  published or sent at once, and no setting allows it.
- The clients can do nothing else: one way to create a post, one way to create an email campaign, and
  reading. A test fails if any other request leaves.
- A person sends each text alone and sees it before. The approval is read again right before the request
  leaves, and the words have to be the ones that the person saw.

**No repeat without knowing**

- Neither service can recognise a repeated request, so the same request twice makes two posts.
- The server tries again by itself only if certainly nothing was made: no connection, or "too many
  requests".
- The database notes that a request leaves before it does. If no clear answer comes, the delivery is
  `unknown`, and a person looks there first.
- To send a text again, the earlier delivery has to be named. A double click gets 409.

**Keys and words**

- The addresses of the services are fixed in the code, so no setting can lead a key elsewhere.
- What a service answers is shown to the person. No log has it, and the key is removed.

## Consequences

- On 2026-12-30 one draft post and one draft email were made in real accounts and read back. A post with
  a time, and networks other than X, were not tried. [Connectors](../CONNECTORS.md) lists what is open.
- All tenants of a server share the two accounts.
- The program does not notice what becomes of a draft. A person can ask for its numbers
  ([ADR-075](0075-results-from-buffer-and-brevo.md)).
- [ADR-077](0077-refusals-and-stored-service-words.md) removes addresses from the stored words of a
  service.

## Alternatives

- *Sending several posts at once.* If some of them failed, that would need a page of its own.
- *Uploading pictures.* The program makes none.
- *Changing or deleting what is there.* It needs more rights, and the person may have worked on it.
- *The packages of the services.* Each needs three requests, and the program's own client checks the
  address.
