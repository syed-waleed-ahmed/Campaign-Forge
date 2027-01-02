# ADR-075: Buffer and Brevo give the totals of what was sent there

- **Status:** accepted
- **Date:** 2026-12-30

## Context

A campaign can hand its posts to Buffer and its emails to Brevo
([ADR-070](0070-buffer-and-brevo-drafts.md)). Both services count what becomes of them. To see these
numbers, a person had to write a file by hand.

## Decision

**What is asked**

- It goes the way of [ADR-074](0074-results-from-google-analytics.md): ask, look, accept.
- **Only what this campaign sent from here**, by the ids in its deliveries. All tenants share the
  accounts, so an id in the request would show one of them the numbers of another.
- An answer covers the newest 60 posts or 20 emails. It is whole, or there is none. A post that was
  deleted at Buffer is left out and remembered for 24 hours.

**What is a number**

- A post or an email gives one row: its total, on the day it went out.
- Only impressions and clicks are taken, because the other measures of the services mean something else.
  An email has clicks and no impressions: a delivered email is not one that somebody saw.
- Buffer writes 0 also when a network reports nothing. So 0 impressions is never a number, and 0 clicks
  is one only if another post of the same account has clicks.

**How it counts**

- The newest total of a text in a channel takes the place of earlier ones from the same service.
- A file and a service never replace each other. Both count, and the page says where they have a channel
  or a text in common.

**Limits**

- They count requests. Buffer: 10 an hour for a tenant and 30 in 24 hours for the server, and 15 in 24
  hours for one tenant where several share it. Brevo: 30 an hour for a tenant and 60 for the server. The
  30 and 100 questions an hour of [ADR-074](0074-results-from-google-analytics.md) are the limits of
  Google alone.

## Consequences

- It was tested with stand-ins. No published post and no sent email of a real account has been read.
  [Results](../RESULTS.md) lists what the documentation leaves open.
- Neither service reports conversions, spend or revenue, so a campaign with such a goal needs another
  source.
- A text that went out twice in a channel has two rows that cannot be told apart. If a newer answer has
  only one, the other goes, and the preview says so.
- A restart forgets the counters and the deleted posts.

## Alternatives

- *The id of the post in each row.* It would tell two posts of one text apart, which is rare, and needs a
  migration.
- *The sums of a channel.* They contain posts that are not of this campaign.
