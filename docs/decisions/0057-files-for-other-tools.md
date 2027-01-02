# ADR-057: Files for other tools, with the origin of each text

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Texts go to ad managers, calendars and mail tools. Since 2 August 2026 the transparency rules in Article
50 of the EU AI Act apply. These points were read on 2026-12-29:

- Who offers a system that writes text has to mark its output in a form that a machine can read, as far
  as this is technically possible (Article 50(2)). The guidelines include open-source systems.
- A visible label on text is a duty only if the text informs the public on matters of public interest and
  nobody reviewed it and is responsible for it (Article 50(4)). The guidelines name advertising text as
  outside this, but not its claims about health, consumer safety or sustainability.
- Plain text cannot carry metadata, as the code of practice says.

Sources: [guidelines C/2026/6005](https://eur-lex.europa.eu/eli/C/2026/6005),
[questions and answers on Article 50](https://digital-strategy.ec.europa.eu/en/faqs/transparency-obligations-under-article-50-ai-act),
[code of practice](https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content).
The code was read in a copy on another site. Nobody with legal training checked this summary.

## Decision

- **Every export says who wrote a text**, where its format has a place for it: a model, by name, or a
  model and a person who edited it. It uses the terms of the IPTC vocabulary for digital sources.
- **Every export says whether a text is approved.** Nothing is held back, because a draft often goes to a
  colleague.
- **The text itself stays as it is.** No label is written into an ad, a post or an email. The person who
  publishes decides whether one is needed.
- The origin is not signed, and there is no watermark. A key in a program on the user's computer would
  prove nothing.
- Ads and posts are CSV, the calendar is iCalendar, and emails are a ZIP file with HTML and text. They
  are made on request and not stored.
- **A cell that a spreadsheet would run as a formula gets a `'` in front.** Hashtags and handles begin
  with such characters, so removing them would damage real texts.
- A calendar entry is a whole day and keeps its id, so a second import updates it.

## Consequences

- The app and the documents do not say that an export complies with a law. This is a decision about a
  product and not legal advice. Whoever offers the program as a service has to check these duties again.
- A program that reads the CSV files has to take the `'` away. Excel with Italian or German settings
  expects semicolons and has to import the file as text.
- The calendar needs the first day of the campaign.
- Somebody who wants to remove the origin can do so.
