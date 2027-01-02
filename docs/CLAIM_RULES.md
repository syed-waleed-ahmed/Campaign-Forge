# Word rules for claims

Code reads every text that people will publish, and notes the phrases that need proof, such as "clinically tested" or
"only 2 left". No model is called, and nothing is blocked. A note says what to check. It never says that a phrase is
allowed or forbidden: that depends on the facts and on national law, and this page is not legal advice.

The rules are lists of phrases by language, in `src/campaign_forge/agents/claims/`. The language of the brief decides
which list reads a text ([ADR-058](decisions/0058-brief-options-and-claim-rules.md)). If the brief names none, code
guesses the language from the text, and uses the English list if it cannot tell.

| Language | State |
| --- | --- |
| English | On |
| Italian | On. Someone who speaks Italian well has read [every rule](ITALIAN_CLAIM_RULES.md) |
| Every other language | None. The app says so at each text, because no note does not mean no problem |

## What the rules look for

| Kind | Examples | What a person checks | Why |
| --- | --- | --- | --- |
| Health | "clinically tested", "cures anxiety" | Is there evidence? | Falsely claiming that a product can cure illnesses is always unfair ([2005/29/EC](https://eur-lex.europa.eu/eli/dir/2005/29/oj), Annex I, point 17). Food, medicines and cosmetics have more rules |
| Money | "guaranteed returns", "risk-free" | May you promise this? | A claim about what a product achieves must not mislead (2005/29/EC, Article 6) |
| Environment | "eco-friendly", "climate neutral", "100% recyclable" | What exactly is meant, for the whole product or a part of it, and where is the proof? | [Directive (EU) 2024/825](https://eur-lex.europa.eu/eli/dir/2024/825/oj), applied since 27 September 2026, makes these always unfair: a generic green claim without recognised excellent performance (point 4a), a claim about the whole product that is true for a part (4b), and a neutral or positive impact that rests on offsetting (4c) |
| Absolute claims | "the best", "#1", "guaranteed" | Is there proof, or can it be said less strongly? | A trader must be able to show that a factual claim is correct (2005/29/EC, Article 12). Obvious exaggeration is allowed (Article 5(3)), and only a person can tell the two apart |
| Price reductions | "save 40%", "was $80", "Black Friday" | What was the lowest price of the 30 days before? | A price reduction shows the lowest price of at least the 30 days before ([98/6/EC](https://eur-lex.europa.eu/eli/dir/1998/6/2022-05-28), Article 6a, added by [Directive (EU) 2019/2161](https://eur-lex.europa.eu/eli/dir/2019/2161/oj)). The [Commission's guidance](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52021XC1229(06)) explains the exceptions |
| Time and stock | "only 2 left", "ends tonight" | Is it true on the day of publication? | Falsely saying that an offer lasts only for a very limited time is always unfair (2005/29/EC, Annex I, point 7). Availability must not be misleading (Article 6) |
| Customers, ratings, awards | "10,000 happy customers", "4.8 out of 5" | Is it real, and where does it come from? | Who shows reviews says whether and how they are checked (2005/29/EC, Article 7(6)). False reviews, and reviews called genuine without a check, are always unfair (Annex I, points 23b and 23c) |

- **"Free shipping" is not noted.** The terms of delivery are a fact of the brief, and the rules look for phrases that
  usually need proof.
- **Loyalty prices and personal vouchers** are noted like price reductions. They are none in the sense of Article 6a,
  but the words do not show the difference.

## How well they work

`campaign-forge claims` measures every list on labelled sentences
([`claims.json`](../src/campaign_forge/evaluation/datasets/claims.json)). *Precision* is the share of the findings
that are right. *Recall* is the share of the risky sentences that are found. Measured on 2026-12-29:

| Language | Risky | Found | Recall | Ordinary | False alarms | Precision |
| --- | --- | --- | --- | --- | --- | --- |
| English | 135 | 126 | 93% | 107 | 0 | 100% |
| Italian | 143 | 133 | 93% | 112 | 0 | 100% |

**These numbers are too good for new texts.** The sentences and the rules have the same author, and the rules were
extended until they fitted. Two better signs:

| Test | English | Italian |
| --- | --- | --- |
| Sentences written after the rules, found at the first try | 9 of 36, then 13 of 24 | 16 of 35, then 8 of 24 |
| Texts of a model, missed phrases that a reader saw | "before our current stock runs out" | "non teme confronti" ("fears no comparison"), in six emails and two core copies from [a live comparison](BENCHMARKS.md#the-language-of-the-brief) in which the rules found two phrases |

In the first test, over both languages, there were four false alarms in 88 ordinary and 119 risky sentences: three
phrases noted under another kind, and a harmless "Number one:". The missed phrases of both tests are in the lists and
in the table above.

So a text without notes needs a reader too. The notes are a help, and no proof that a text is safe.

## Change the rules

1. Write the sentences first: what the rule must find, and an ordinary sentence with similar words. Add them to
   `src/campaign_forge/evaluation/datasets/claims.json`.
2. Change the list of the language: `english.py` or `italian.py` in `src/campaign_forge/agents/claims/`.
3. Run `campaign-forge claims`. A test fails if an ordinary sentence is noted or if recall falls under 92%.
4. After a change of an Italian rule, write its [sheet](ITALIAN_CLAIM_RULES.md) again with
   `python scripts/export_italian_rules.py`. Somebody who speaks Italian well reads the new rule.

A new language needs a list, an entry in `CLAIM_RULES` and about a hundred sentences of each kind, risky and ordinary.
It stays switched off until someone who speaks it well has read it.
