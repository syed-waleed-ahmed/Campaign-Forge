# ADR-074: Results from a service, after a look at them: Google Analytics

- **Status:** accepted, changed by [ADR-075](0075-results-from-buffer-and-brevo.md)
- **Date:** 2026-12-30

## Context

Results came only from files ([ADR-056](0056-results-from-imported-files.md)). Google Analytics already
counts who comes through the links that the program makes. To bring these counts back, a person had to
build a report, save it and import it, again and again.

## Decision

**For every service**

- **Ask, look, accept.** The preview says what would be saved, what would be replaced and what is left
  out. Nothing runs on a schedule.
- **What is saved is what was seen.** Saving needs the fingerprint of the preview. An answer is held for
  15 minutes. After that the service is asked again, and other numbers are refused.
- **The number of questions is limited**, for a tenant and for the server, because all who use the server
  share the quota of a service.

**What counts**

- Visits and key events are measures of their own. They stand beside the clicks of a channel and are
  never added to them, because both count the same people.
- An answer counts for all its days, so no row means no visit. For each day only the newest answer
  counts.
- A visit counts if its link has the name of this campaign and a text of it.
- What limits the numbers, such as a sample or days that are not final, is saved with them and shown. It
  can hide that a goal was reached, so it never decides that a goal was missed.

**Google Analytics**

- One report of the Data API, with a service account that can only read. The key file is read when it is
  needed, and is in no table, answer or log.
- The package `google-auth` only signs. The requests go through the program's own client to fixed hosts.

## Consequences

- It was tested with a stand-in that follows the documentation as read on 2026-12-30, and not with a real
  property.
- Two campaigns whose names give the same tag cannot be told apart. The preview says so.
- Everyone who may edit can ask for the visits of any campaign name in the property.
  [Results](../RESULTS.md) says to set it up only if all of them may.
- [ADR-075](0075-results-from-buffer-and-brevo.md) adds Buffer and Brevo, with limits that count
  requests.

## Alternatives

- *The library `google-analytics-data`.* It brings gRPC for one request with a JSON body.
- *Signing in with the person's Google account.* It needs a registered app with a secret, and a stored
  token that opens everything that the person can see.
- *Adding visits to clicks.* The sum would count people twice.
- *Asking every night.* The program would act without a person, and a wrong setting would be noticed
  late.
