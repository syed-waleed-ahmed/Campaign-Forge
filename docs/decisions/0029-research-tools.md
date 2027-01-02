# ADR-029: Research only searches, and cites only what it retrieved

- **Status:** accepted
- **Date:** 2026-11-10

## Context

A model that reads web pages can be given instructions by them, and a model that can choose an address
can be made to open one inside the network of the server. Models also invent sources.

## Decision

- **No address comes from a model.** An agent sends search queries to the tools that it is allowed to
  use: Wikipedia, which needs no key and is the default, and Tavily with a key.
- **Only the user names an address.** The program opens it through one fetcher that checks every redirect
  against internal addresses, follows `robots.txt`, and limits size, time and type of content.
- **Citations are checked.** A citation is the id of evidence. The contract refuses an id that was not
  retrieved in this run. An artifact contains the evidence that it cites.
- **Competitors are not invented.** Competitor research names only those in the brief, in the user's
  sources or in the evidence.
- **The fact checker judges each claim against its excerpt.** The model returns a verdict by number, and
  code assigns it to the claim.
- **Without evidence there is no external claim.** The agents then work in a mode where everything is
  labelled as an assumption.

## Consequences

- Research costs one extra model call for each agent that searches.
- The connection goes to the address that was checked ([ADR-064](0064-signed-webhook.md)), so a name that
  changes its address in between does no harm.
- A campaign has sources of its own, which are pasted text ([ADR-071](0071-campaign-sources.md)).
- A citation shows that a source was retrieved and that it was judged to support the claim. It does not
  show that the source is right.
