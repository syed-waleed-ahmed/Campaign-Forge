# ADR-062: The assistant proposes, code checks, the user applies

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A question such as "which texts still follow the old brief?" is easier to write than to find in the app.
Whoever answers it has read the brief, the texts and the notes, and any of them can hold the words of a
stranger. A model that has read such words must not trigger anything that matters.

## Decision

- **Text and typed proposals.** An answer is text and up to three proposals: change fields of the brief,
  give a fact another value, change a text or a part of it, or write one text again. There is no other
  action, and the agent has no tool. Approving, launching and sending are not among them.
- **Checked twice.** Code checks each proposal when the answer arrives and adds the old value itself.
  When the user presses Apply, it checks again that everything is as it was shown. A proposal that does
  not hold is refused with the reason.
- **The same way as by hand.** A proposal is applied through the services that a click uses.
- **Everything that it reads is framed as untrusted**, except the new question: the brief, the overview,
  the fact sheet, results, the texts that the question names, and earlier messages. Code builds the
  prompt within 4,000 tokens.
- **Results are told, not explained.** The prompt forbids a cause, an estimate and a forecast. Code lists
  every number of an answer that the campaign does not have.
- **An answer is in the language of the question.**
- It is a run of its own that is kept in memory. The conversation is in the database, and not in a run
  record.

## Consequences

- An answer needs one model call, and three at most.
- The assistant is the only agent that reads the fact sheet. It writes no text, so the rule of
  [ADR-048](0048-fact-sheet-per-campaign.md) holds.
- Code cannot tell whether a proposal is what the user meant, or whether an instruction in the data led
  to it. The old and the new value are there to be read.
- Code cannot tell a cause in an answer from a fact.
- A value that the assistant proposes for a fact can be wrong, and from then on the texts are compared
  with it.
