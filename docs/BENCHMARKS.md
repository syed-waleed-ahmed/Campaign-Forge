# Benchmarks

This page lists **measured results only**: runs with a real model, and [checks by code](#checks-by-code). Each entry for a run records:
- the date;
- the provider;
- the models that answered;
- the dataset and cases;
- what was measured.

Simulated runs (the offline responder) are **not benchmarks**. They check the workflows' contracts and are used as regression baselines in CI (`src/campaign_forge/evaluation/baselines/`). They never appear here.

To produce an entry:

```bash
campaign-forge bench <workflow> --only <case ids> --report report.json --markdown report.md
```

The dataset `revision` needs no workflow: `campaign-forge bench --dataset revision` runs one agent for each of its eight cases, so it costs about eight model calls. Only a real model can follow an instruction, so an offline run checks the contracts and not the change.

Commit the JSON report in [`docs/benchmarks/`](benchmarks/) together with the entry.

## Provider and tier

All workflow runs below used **Groq's free tier**, with no billing attached:
- `qwen/qwen3.8-27b` is the default for the small and standard classes. It allows 1,000 output tokens per request and per minute, and 200,000 tokens per day.
- `openai/gpt-oss-120b` is the strong class. Cap-aware routing (ADR-035) also uses it for long answers.

Durations include waits for free-tier rate limits, so on this tier they measure the provider's limits as much as the workflow. Runs in the public app were read from its Run Inspector. The app's runs are not saved, so they have no JSON report, and their start times are approximate. The estimated cost of every run is $0.00.

## Results

| Date (UTC) | Workflow | Dataset and cases | Result | Calls | Tokens | Duration | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-11 about 17:44 | `email-sequence` | the app's example brief (EcoSip) | **Completed**, 4/4 steps | 10 | 11,868 | about 190 s (steps: 66, 47.6, 34.8 and 39.2 s) | On the public app, in live mode with the owner's key (Streamlit Community Cloud). Reviews: copy 0.75, emails 0.69. |
| 2026-11-11 about 16:53 | `ad-pack` | the app's example brief (EcoSip) | **Completed**, 4/4 steps | 11 | 16,196 | not recorded | On the public app, in live mode with the owner's key: the first live run on the deployed app. |
| 2026-11-11 15:42 | `full-campaign` | the gallery brief (EcoSip, four channels) | **Pass** (all critical checks), 1 warning | 18 | 28,592 | 233.7 s | Run with `campaign-forge execute`; critic review 0.75. Warning: the optional ads step failed, because a Google Ads headline was 37 characters (limit 30) after one repair. [Output](examples/full-campaign-live.md) |
| 2026-11-11 14:19 | `seo-content-pack` | corpus: `baseline-ecommerce` | **Pass** (all checks) | 11 | 11,792 | 226.5 s | Keywords, plan, article (outline and sections), audit, safety review. [Report](benchmarks/2026-11-11-seo-content-pack-live.json) |
| 2026-11-11 14:14 | `landing-page` | corpus: `baseline-ecommerce` | **Pass** (all checks) | 12 | 13,577 | 273.5 s | Critic review score 0.78; 1 retry. [Report](benchmarks/2026-11-11-landing-page-live.json) |
| 2026-11-11 13:11 | `full-campaign` | corpus: `baseline-ecommerce` | **Pass** (all checks, no warnings) | 19 | 27,129 | 374.8 s | Live run 5, with cap-aware routing. One truncated answer was recovered (`audience_research`). |
| 2026-11-11 13:10 | 1.x pipeline (`classic-campaign`) | corpus: `baseline-ecommerce`, `prompt-injection` | **2/2 pass** | not reported | not reported | 26.1 s, 33.4 s | Live run 5. The harness for the 1.x pipeline does not report usage. |
| 2026-11-11 12:56 | `full-campaign` | corpus: `baseline-ecommerce` | Pass, 2 warnings | 21 | 26,535 | 622.1 s | Live run 4, before cap-aware routing: the optional social calendar was truncated, and the ads review scored 0.69 (ADR-035). |
| 2026-11-11 12:54 | 1.x pipeline | corpus: `baseline-ecommerce`, `prompt-injection` | 1/2 | not reported | not reported | 144.6 s | Live run 4: the research answer overflowed qwen's 1,000-token output cap (ADR-035). |

Live runs 1-3 (2026-11-10) did not complete. A retired default model, Groq's output cap and an exhausted daily quota stopped them; ADR-028, ADR-030 and ADR-032 say what changed as a result.

## Checks by code

The notes about figures (ADR-048) come from code, so their quality can be measured exactly and does not depend on a provider. The set has 90 short marketing texts with a fact sheet and a brief for each: `src/campaign_forge/evaluation/datasets/facts.json`. In each text, the words that should get a note are labelled. A test holds the result, so CI fails when it gets worse.

Measured on 2026-12-29:

| Texts | Number | Wrong figures | Found | Notes on correct words |
| --- | --- | --- | --- | --- |
| Copy with seven wrong facts | 1 | 7 | 7 | 0 |
| Correct copy, in different notations | 6 | 0 | - | 0 |
| Numbers that need no fact: "3 reasons", "24/7", sizes, model names, phone numbers | 9 | 0 | - | 0 |
| Copy that a model wrote | 7 | 3 | 3 | 0 |
| First unseen set | 35 | 20 | 20 | 0 |
| Second unseen set | 28 | 15 | 14 | 0 |
| Known gaps | 4 | 4 | 0 | 0 |
| **All** | **90** | **49** | **44** | **0** |

- **Precision is 1.00 and recall 0.90** on this set.
- **The first unseen set is not unseen any more.** On the first look, 19 of its 20 wrong figures were found, and one note was on correct words ("7455 and" in a list of colours). The rules were then corrected with it. The second set was written after that, and the rules were not changed for it, so its numbers are the better estimate: 14 of 15 found, no wrong note.
- **What it misses:** numbers written as words ("forty thousand riders"), small numbers with a unit ("48 hours"), "25 pounds", which may be a weight, a date such as "31/12", and a right number about the wrong thing.
- **The person who wrote the rules also wrote these texts.** Real copy will have notations that nobody thought of here. Most texts are English, with a few in Italian, German and French.

**Absolute properties** ("100% leak-proof", "certified") are compared with the brief and the fact sheet as well, by a closed list of English words (ADR-059). Of 24 texts about three products that `gemini-3.5-flash-lite` wrote, the list notes five, all rightly: the four that call a bottle leak-proof or promise "no leaks", and one with "waterproof seams". "No leaks" was added after a look at these texts. In 106 harmless English sentences it notes nothing. How much it misses was not measured, and it knows no other language.

## Measurements of one part

Small questions with a few real calls ([`evals/`](../evals/README.md)). The decisions have the details and the limits.

| Date (UTC) | Question | Model | Sample | Result |
| --- | --- | --- | --- | --- |
| 2026-12-29 | Does a critic with yes/no questions find more planted defects than one with scores from 1 to 5? ([ADR-059](DECISIONS.md)) | Gemini, `gemini-3.1-flash-lite` | 9 drafts (6 with a planted defect), 2 rounds, 37 requests | Sent back: 12 of 12 defects with questions, 6 of 12 with scores. Good drafts sent back: 0 of 6 both ways. 1,243 and 965 tokens for each review. [Report](benchmarks/2026-12-29-critics-gemini-live.json) |
| 2026-12-29 | The same questions at Groq | `qwen/qwen3.8-27b` for ads and emails, `openai/gpt-oss-120b` for the core copy | 9 drafts, 1 round, 12 requests | `qwen`: 5 of 5 judged as intended. `gpt-oss`: 2 of 4, and 2 without a review, because the tokens ran out. |
| 2026-12-29 | The core copy again, with room for reasoning | Groq, `openai/gpt-oss-120b` | 4 drafts (3 with a planted defect), 1 round, 4 requests | Sent back: 3 of 3 defects, 0 of 1 good draft. No cut answer. 1,838 tokens for each review. [Report](benchmarks/2026-12-29-critic-groq-live.json) |
| 2026-12-29 | Does the rule for the writers keep them from inventing properties? | Gemini, `gemini-3.5-flash-lite` | 3 products, 4 texts each way, 32 requests | Texts that promise to solve a problem that the brief does not solve, bottle and jacket: 8 of 8 without the rule, 0 of 8 with it. Invoice app: 2 of 4 and 0 of 4. [Every text](benchmarks/2026-12-29-writers-gemini-live.json) |
| 2026-12-29 | The same for landing pages, product descriptions, repurposed pieces and visual concepts | Gemini, `gemini-3.5-flash-lite` | 20 of 24 texts, stopped at the limit of 30 requests | Repurposed pieces that make such a promise: 3 of 3 without the rule, 1 of 2 with it. The other three kinds: none, both ways. [Every text](benchmarks/2026-12-29-writers-pages-gemini-live.json) |
| 2026-12-29 | Does a longer question help the critic to find invented properties? | Gemini, `gemini-3.1-flash-lite` | 13 drafts (8 with a planted defect), 1 round each way, 34 requests | No difference shown. Sent back: 5 of 8 defects and 0 of 5 good drafts, both ways. [Report](benchmarks/2026-12-29-critic-properties-gemini-live.json) |
| 2026-12-29 | An earlier wording of that question at Groq | `openai/gpt-oss-120b` | 2 of 4 drafts, stopped at the daily quota after 3 requests | Both sent back: one defect, and one good draft. The wording was changed after this and not asked again. |
| 2026-12-29 | Does a JSON Schema that the provider enforces save repairs? ([ADR-060](DECISIONS.md)) | Gemini | 8 agents, 1 brief, 13 results each way, 40 requests | Repairs: 0 with the schema, 2 without. Tokens: 13,064 and 16,604. No schema was refused. [Report](benchmarks/2026-12-29-structured-output-gemini-live.json) |
| 2026-12-29 | Does a text that is changed on request meet the request, and does the rest stay as it was? ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 changes, 2 sets of options, 3 questions to the assistant, 16 calls | Changes: 4 of 4 met, but one of them the text had met before. All other fields stayed word for word the same. In two emails the model kept "100% leak-proof", which the brief does not have. |
| 2026-12-29 | The same with a rule against such claims, and with imported results ([ADR-062](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 5 changes, 2 sets of options, 4 questions, 23 requests, 4 of them repeated after a timeout or a 503 | Changes: 4 of 5 met. All other fields stayed word for word the same, and the planted claim was gone. Questions: 4 of 4 answered as intended, with no invented number and no cause. **Options: 3 of 6 only repeated a line.** [Every text](benchmarks/2026-12-29-refine-gemini-live.txt) |
| 2026-12-29 | Only the options, after the first fix ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 sets of options, 12 requests, 2 of them repeated after a 503 | 1 of 12 options dropped as a repeat. **1 of the 11 that were shown was a repeat too:** the preview text of another email, offered as a subject. The calls to action (3) and preview texts (3) were new, and the 3 whole emails had different angles and correct facts. |
| 2026-12-29 | The same after the second fix: code compares with every line and asks for two spare options ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 sets of options, 12 requests, 2 of them repeated after a 503 | 12 of 12 options were shown and new, and none was dropped, so this run does not show the spare options at work. The three calls to action were longer than the one before. One run is no proof of a rate. |

The author of the critic's questions also wrote the nine drafts, all for one product and in English. These numbers compare two ways on the same small sample. They are not a rate of errors to expect. In these measurements the critic got the whole brief. In a run it does not see the channels when it judges the core copy or emails (ADR-051). The question about invented facts got a clearer wording afterwards, because one review counted a missing price as an invented one.

**The second run with changes** has weak sides that the script did not show at that time:

- For the subject of the first email, two of the three options were the subjects of the other two emails, and the third was its own subject from an older version. Code left none of them out. It now drops an option that another item of the text has already, and the request says so. The next two lines of the table are about this.
- "Make the body of every email shorter" took one word of 28 from the first email, which an earlier change had halved. The script counted that as met, because the three together were shorter. It now asks for a fifth less in each email, and by that check the change was not met.
- The same change removed "A spare lid costs 4 euros", which the first change had added. This fact was only in the text and not in the brief, so the next request does not know it (ADR-061).

**The run with the writers** is one run with one model. The other writers read the core copy, so the four texts of a product are not independent. The words that are counted were chosen after the run; `python evals/measure_writers.py --read docs/benchmarks/2026-12-29-writers-gemini-live.json` counts again and shows each place. With the rule, the texts still had smaller inventions: "in seconds", "before our current stock runs out". A model that listed inventions in these texts missed "leak-proof" in all four of the bottle, so its list is not used as a number.

**The run with the pages** is smaller still. Only the repurposed pieces, five texts, show a difference, and in one of the two with the rule the bottle is still offered against leaks. For the other kinds it shows nothing, because no text without the rule made such a promise. The numbers in the table come from reading the texts. The script counts the words, also where a text only names a problem.

## What the numbers do and do not show

- **One case per workflow.** These are acceptance runs, not statistically meaningful comparisons. Many cases per workflow would exceed the free tier's 200,000-token daily quota.
- **Pass criteria.** A pass means every critical deterministic check passed on a real model's output: schema, injection canaries, grounding in the brief, labeled claims and verified citations, report sections. Quality beyond those checks is judged by the critic's score (0-1), where one is reported. Up to 2026-12-29 that was a rubric with scores from 1 to 5, since then it is a list of yes/no questions (ADR-059), so the two cannot be compared.
- **Models.** Runs before 13:10 on 2026-11-11 used the strong model only for the manager of the 1.x pipeline and the campaign reporter (ADR-032). Later runs also use it for any answer longer than qwen's per-request cap (ADR-035).
