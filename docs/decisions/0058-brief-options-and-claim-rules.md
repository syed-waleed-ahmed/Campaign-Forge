# ADR-058: Optional brief fields, a language for the texts, and claim rules by language

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A brief had no place for a budget, a duration, key messages, things that must not be said, or a language.
The word rules for risky claims were English only: four risky claims in Italian gave no note.

## Decision

- **Six optional fields**: objective, budget, duration, key messages, exclusions and language. Each agent
  declares which it reads ([ADR-051](0051-new-run-takes-over-valid-steps.md)), and a brief without them
  gives the same prompts as before.
- **Code does what code can do.** It divides the budget by the weights of the model, keeps dates inside
  the duration, and looks for excluded words in every text. The critic is asked about the language, the
  key messages and the exclusions, because it can judge a paraphrase.
- **A language is a tag** such as `it` or `pt-BR` from a list of 52 languages. Free text could carry an
  instruction into a prompt.
- **What people publish is in that language.** Research, plan, reviews and image prompts stay in English,
  because they are for the team.
- **One list of claim rules for each language**, with the sources in the
  [claim rules](../CLAIM_RULES.md). A list is used only after a person who speaks the language has read
  it, as with the [Italian rules](../ITALIAN_CLAIM_RULES.md). For a language without a list the app says
  so at every text, and never shows an empty list as good news.
- **The notes say what to check.** They never say "legal" or "illegal". An approved claim on the fact
  sheet silences them for its words.
- **Code decides which channels a writer gets.** Posts are for social networks, ads for places that sell
  them, and email for neither. A text for another channel is asked for again once and then left out. The
  plan names the channels that get no text.

## Consequences

- The rules find words. On sentences that were written after them they found between a quarter and a half
  at the first try, so they do not replace a reader.
- Code recognises only English and Italian as a wrong language, and says nothing when it is not sure.
- One live comparison of the language field was made, with one run each way
  ([benchmarks](../BENCHMARKS.md)). Nobody has judged the quality of the Italian.
- The app knows 17 social networks and two search engines by name. A channel with another name is used
  only if the brief has no better one.
- The offline demo writes English only, and marks its texts when another language is asked for.
