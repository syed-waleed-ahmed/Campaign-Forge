# ADR-049: Approved versions, campaign dates, a launch check and an activity log

- **Status:** accepted, changed by [ADR-055](0055-brands-and-audiences.md) and
  [ADR-059](0059-critic-on-another-model.md)
- **Date:** 2026-12-29

## Context

What embarrasses in a launch is small: a text that nobody read, two different prices, a `[City]` that
nobody filled in, an email after the last day. Code can find these if it knows what a person approved and
when the campaign runs.

## Decision

- **An approval belongs to one version of a text.** A new version is not approved. The approval keeps a
  digest of the settings, so it can be seen when it was given for an older brief.
- A text is a draft or approved. There is no state in between, because nothing would read it.
- **A campaign has a first and a last day**, both optional, and can be active or completed. A state locks
  nothing.
- **The launch check is code.** It looks for texts that are not approved or out of date, gaps, lengths,
  different prices, figures without a source, missing links, and days outside the campaign. Each finding
  names the text and the field. A rule that cannot be checked says why and does not count as passed.
- **It blocks nothing.** Going live with open points needs a reason.
- **Merge fields** such as `{first_name}` are allowed once for the whole campaign. "TBD", "lorem ipsum"
  and `example.com` are never allowed.
- **An activity log keeps what happened.** The database refuses to change an entry. Changes of the brief
  within ten minutes are one entry.

## Consequences

- "Active" is what a person decided. The program publishes nothing and does not know what is online.
- [ADR-055](0055-brands-and-audiences.md) adds a rule for the brand and
  [ADR-059](0059-critic-on-another-model.md) one for properties, so the check has up to ten rules.
- [ADR-073](0073-team-workspace-and-roles.md) adds the name of the person to approvals and to the log.
