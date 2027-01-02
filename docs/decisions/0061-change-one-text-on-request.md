# ADR-061: One text changes on request, and code keeps the rest

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A person who wanted "shorter, and mention the warranty" could edit the text or generate the campaign
again. A model that is asked for one change rewrites more than that, and cannot be trusted to say so.

## Decision

- **A change.** The agent that wrote the text runs again as a run of one step, with the text as its
  draft, the instruction, and the brief, brand and core copy of today. Its rules, limits and budget are
  the same.
- **One part.** For a part such as the subject of the second email, the model returns only that part.
  Code puts it into the old text and checks the whole, so nothing else can change.
- **Options.** The agent `option_writer` writes 2 to 5 versions of one part in one call. Code drops an
  option that repeats a text, breaks a limit or uses a banned term. For a part of up to 500 characters it
  asks for two spare ones. Nothing changes until a person picks one.
- **The text is no source.** In a sentence that is written again, facts come from the brief, the user's
  sources and the request, because an earlier answer may have made something up.
- **Both make a new version**, with the request as its note. It keeps the brief digest of the text that
  it came from.
- **A changed text is a text of a model.** To ask for a change is not to edit. An earlier edit by a
  person is still named in the exports.
- **If somebody edited the text meanwhile**, the result waits until a person adds or drops it.
- The next generation reads the changed text, as it reads an edit
  ([ADR-051](0051-new-run-takes-over-valid-steps.md)).

## Consequences

- A request usually needs one model call, and four at most. It is a run of the campaign, so there is one
  at a time.
- The marketing plan and the article cannot be changed in this way.
- Code cannot check whether the change is what the person meant. The comparison of the two versions shows
  it.
- A fact that is only in the text can be lost when its sentence is written again.
- Measured on 2026-12-29 with `gemini-3.5-flash-lite` on one email sequence: 4 of 5 changes met their
  request, and all other fields stayed word for word the same ([benchmarks](../BENCHMARKS.md)).
