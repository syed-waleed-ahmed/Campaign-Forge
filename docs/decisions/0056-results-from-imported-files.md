# ADR-056: Results come from imported files

- **Status:** accepted, changed by [ADR-074](0074-results-from-google-analytics.md)
- **Date:** 2026-12-29

## Context

A marketer wants to know what a campaign did. The program has no access to ad accounts, and a tool that
writes with a model must not give the impression that it knows results.

## Decision

- A number on the page Results was in an imported file, or code computes it from such numbers. There is
  no estimate and no forecast, and no model reads the file.
- An import is a CSV file with a row for each day and channel. A preview shows how it was read, and only
  a second step saves it.
- **What is missing stays missing.** A measure that a row does not have is empty and never 0, and a sum
  with such a row is empty too.
- **A part of a sum can still decide a target.** What is known is a lower limit, so it can show that a
  goal was reached or a cost limit was exceeded.
- **A date that can be read in two ways** is not guessed. The person chooses.
- **Nothing counts twice.** The same rows are refused. If two imports have the same day and channel, the
  newer one counts.
- **Rows find their text through a tag** in `utm_content`, such as `ads-2-v3`. Code builds the links with
  the tags.
- **Two texts are compared only with enough data**: the size of a test with 5% false alarms and 80%
  power. Below it the page says that there is not enough data. Above it a two-proportion z-test decides.

## Consequences

- [ADR-074](0074-results-from-google-analytics.md) and [ADR-075](0075-results-from-buffer-and-brevo.md)
  add services as a second way in. They follow the same rules.
- The texts were usually not shown to people at random, so a difference is no proof that the text caused
  it. The test also counts every impression as independent, and one person can see an ad several times.
  The page says the first of these, and the real uncertainty is larger than the numbers say.
- A report without days, such as a monthly total, cannot be imported.
- An import can have 20,000 rows, and a campaign 50 imports. Money has the currency of the file.
