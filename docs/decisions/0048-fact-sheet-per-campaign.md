# ADR-048: A fact sheet for each campaign, compared with its texts by code

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A model writes prices, percentages and dates that nobody gave it, and a real price changes after the
texts are written. Both look like correct text. A second model that checks them would cost calls and make
mistakes of its own.

## Decision

- **A campaign has a fact sheet.** A line has a name, a kind (price, percentage, rating, date, number or
  approved claim), a value and a source. Only a person writes it.
- **The figures of the brief count too**, and so do the dates of the campaign. The goal does not count:
  "sell 500 bottles" is not a fact yet.
- **Code compares values.** `EUR 29`, `29,00 EUR` and "29 euros" are the same. A figure that nothing
  backs gets a note at its field. Small counts such as "3 reasons" get none, because a note that is often
  wrong is soon ignored.
- **A person can mark a figure as right** in one text, and take the mark back.
- **A changed fact keeps its former values.** Texts and fields of the brief that still have one are
  listed, and "replace" writes the new value as a new version, one text at a time.
- **No writer reads the fact sheet.** It checks texts and does not write them. A run knows a price only
  from the brief, so a changed fact alone repeats no step. The assistant reads the sheet
  ([ADR-062](0062-assistant-proposes-user-applies.md)).

## Consequences

- Everything here is advice. No note blocks a save, an approval or a launch.
- The check compares values and not meaning. With "20%" on the sheet, every "20%" is backed, also a wrong
  one.
- Numbers in words and small numbers with a unit, such as "48 hours", are not found.
- The rules know the currencies, months and separators of English, German, French, Spanish and Italian.
  The [benchmarks](../BENCHMARKS.md) say how often the check is right.
