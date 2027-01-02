# ADR-064: A signed webhook for approved texts, sent when a person asks

- **Status:** accepted
- **Date:** 2026-12-29

## Context

An approved text had to be copied by hand into the program that publishes it. Connections to single
services would each need an account, a library and a review.

## Decision

- **One webhook for each server**, set in the environment. The API cannot change the address, because
  whoever has a key could otherwise send requests from the server to any place.
- **A person asks for every delivery.** An approval says that a text is right, and sending says that it
  should go out. `CF_WEBHOOK_ON_APPROVAL` joins the two.
- **The format is Standard Webhooks**: HMAC-SHA256 over id, time and body ([webhook](../WEBHOOK.md)).
- **A delivery is a row in SQLite**, and a thread of the server sends what is due. A row is claimed for
  two minutes, so two servers do not send it twice.
- **The row has no copy of the text.** The approval is read again before each attempt, so a text whose
  approval was taken back does not go out.
- The connection goes to the address that was checked, and redirects are not followed.
- There are six attempts within about six hours. An answer such as 404 ends them at once. What has waited
  for more than a day is not sent.

## Consequences

- A message can arrive twice if an answer gets lost. A receiver has to compare the id.
- All tenants of a server share the webhook.
- The answer of a receiver is not kept, only its status.
- [ADR-070](0070-buffer-and-brevo-drafts.md) adds two services that need more care.
