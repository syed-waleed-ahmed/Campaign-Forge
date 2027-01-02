# ADR-071: A campaign has its own sources

- **Status:** accepted
- **Date:** 2026-12-30

## Context

A customer interview says more about an audience than a model knows, and a campaign had no place for one.
The research also cut each document after 700 characters and did not say so.

## Decision

- **A source is text** that a person pastes or takes from a `.txt` or `.md` file, with a title and, if
  wanted, an address and a date. The server never opens the address.
- **It is evidence and not a fact.** The research reads it and names it in a finding. What a text may
  state as true is in the brief and the fact sheet ([ADR-048](0048-fact-sheet-per-campaign.md)). The page
  of a competitor must not make a claim true in an ad.
- **Limits.** A campaign has 10 sources of 20,000 characters. Together they get 6,000 bytes of a request,
  with titles and addresses, because Groq's free tier takes 8,000 tokens a minute for its strong model.
- **Nothing is cut in silence.** The same function decides what a step sends and what the page says:
  "Only the first 5,982 of 18,000 characters are read".
- **A change of a source is a change of the campaign.** An approved plan does not start after it, and the
  steps that depend on the sources run again ([ADR-051](0051-new-run-takes-over-valid-steps.md)). Sources
  as they were bring their texts back.
- **The same text from the same place is one source**, and a second one is refused.
- **The writers do not read the sources.** They get the findings with their basis. Only the writer of
  articles reads them itself.
- **A source is untrusted.** It goes into a prompt as framed data, and an id of evidence inside it is
  broken up.

## Consequences

- Sources go to the provider of the model with the next run, like the brief. The plan names the provider.
- A text cannot say which source it rests on.
- Characters that need more bytes leave less room: 6,000 characters in English, and about 2,000 in
  Japanese.
- Without a source, the prompts are the same as before, so older campaigns kept their steps.
- Whether texts get better with sources is not shown. The [benchmarks](../BENCHMARKS.md) have one small
  run of 2026-12-31.

## Alternatives

- *PDF and Word files.* Each needs a parser for files of strangers, and the text of a table often comes
  out in the wrong order.
- *A summary of long sources by a model.* It costs calls, and a finding would rest on words that nobody
  wrote.
- *Picking the parts that fit.* It needs a measurement first. Until then the start of a text counts,
  which is a rule that a person can follow.
