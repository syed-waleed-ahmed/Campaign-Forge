# Word rules for claims

Code reads every text that people will publish and notes the phrases that need proof. No model is called, and nothing is blocked. A note says what to check. It never says that a phrase is allowed or forbidden: that depends on the facts and on national law, and this page is not legal advice.

The rules are lists of phrases by language, in `src/campaign_forge/agents/claims/`. The language of the brief decides which list reads a text ([ADR-058](DECISIONS.md)).

| Language | State |
| --- | --- |
| English | On |
| Italian | Written, but switched off until someone who speaks Italian well has read them ([the sheet to read](ITALIAN_CLAIM_RULES.md)) |
| Every other language | None. The app says so at each text, because no note does not mean no problem |

## What the rules look for

| Kind | Examples | What a person checks | Why |
| --- | --- | --- | --- |
| Health | "clinically tested", "cures anxiety" | Is there evidence? | Falsely claiming that a product can cure illnesses is always unfair ([2005/29/EC](https://eur-lex.europa.eu/eli/dir/2005/29/oj), Annex I, point 17). For food, medicines and cosmetics there are more rules. |
| Money | "guaranteed returns", "risk-free" | May you promise this? | A claim about what a product achieves must not mislead (2005/29/EC, Article 6). |
| Environment | "eco-friendly", "climate neutral", "100% recyclable" | What exactly is meant, for the whole product or a part of it, and where is the proof? | [Directive (EU) 2024/825](https://eur-lex.europa.eu/eli/dir/2024/825/oj), applied since 27 September 2026, adds to the practices that are always unfair: a generic green claim without recognised excellent performance (point 4a), a claim about the whole product that is true for a part (4b), and a neutral or positive impact that rests on offsetting (4c). Its recitals name many of these phrases. |
| Absolute claims | "the best", "#1", "guaranteed" | Is there proof, or can it be said less strongly? | A trader must be able to show that a factual claim is correct (2005/29/EC, Article 12). Obvious exaggeration is allowed (Article 5(3)), and only a person can tell the two apart. |
| Price reductions | "save 40%", "was $80", "Black Friday" | What was the lowest price of the 30 days before? | A price reduction shows the prior price: the lowest one of at least the 30 days before ([98/6/EC](https://eur-lex.europa.eu/eli/dir/1998/6/2022-05-28), Article 6a, added by [Directive (EU) 2019/2161](https://eur-lex.europa.eu/eli/dir/2019/2161/oj)). There are exceptions. The [Commission's guidance](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52021XC1229(06)) explains them. |
| Time and stock | "only 2 left", "ends tonight" | Is it true on the day of publication? | Falsely saying that an offer lasts only for a very limited time is always unfair (2005/29/EC, Annex I, point 7). Availability must not be misleading (Article 6). |
| Customers, ratings, awards | "10,000 happy customers", "4.8 out of 5" | Is it real, and where does it come from? | Who shows reviews says whether and how they are checked (2005/29/EC, Article 7(6)). False reviews, and reviews called genuine without a check, are always unfair (Annex I, points 23b and 23c). |

"Free shipping" is not noted: the rules look for phrases that usually need proof, and the terms of delivery are a fact of the brief. Loyalty prices and personal vouchers are not price reductions in the sense of Article 6a, but the rules cannot tell them apart from the words.

## How well they work

`campaign-forge claims` and the Evaluation Lab measure every list on labelled sentences (`evaluation/datasets/claims.json`), whether it is switched on or not. *Precision* is the share of the findings that are right. *Recall* is the share of the risky sentences that are found.

| On 2026-12-29 | Risky | Found | Recall | Ordinary | False alarms | Precision |
| --- | --- | --- | --- | --- | --- | --- |
| English, the rules of 2.1.7 | 135 | 28 | 21% | 107 | 9 | 76% |
| English | 135 | 126 | 93% | 107 | 0 | 100% |
| Italian (switched off) | 143 | 133 | 93% | 112 | 0 | 100% |

**These numbers are too good.** The sentences and the rules have the same author, and the rules were extended until they fitted. Sentences written after the rules show better what to expect of new texts: at the first try the rules found 9 of 36 and then 13 of 24 in English, and 16 of 35 and then 8 of 24 in Italian. There were four false alarms in 88 ordinary and 119 risky sentences: three phrases noted under another kind, and a harmless "Number one:".

Texts of a model are the better test. In six Italian emails and two core copies from [a live comparison](BENCHMARKS.md#the-language-of-the-brief) the Italian rules found two phrases, both "sostenibile", and missed "non teme confronti" ("fears no comparison"), which a reader saw. In English texts of a model a reader found "before our current stock runs out", which the rules did not know. Both phrases and their close variants are in the lists and in the table above now, so they no longer show what the rules miss.

So a text without notes still needs a reader, and the notes are a help and not a check that a text passes.

## Changing the rules

1. Write the sentences first: what the rule must find, and an ordinary sentence with similar words. Add them to `claims.json`.
2. Change the list of the language and run `campaign-forge claims`. A test fails when an ordinary sentence is noted or when recall falls under 92%.
3. A new language needs a list, an entry in `CLAIM_RULES` and about a hundred sentences of each kind. It stays switched off until someone who speaks it well has read it.
