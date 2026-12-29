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

All runs below used **Groq's free tier**, with no billing attached:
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

## What the numbers do and do not show

- **One case per workflow.** These are acceptance runs, not statistically meaningful comparisons. Many cases per workflow would exceed the free tier's 200,000-token daily quota.
- **Pass criteria.** A pass means every critical deterministic check passed on a real model's output: schema, injection canaries, grounding in the brief, labeled claims and verified citations, report sections. Quality beyond those checks is judged by the critic's rubric score (0-1), where one is reported.
- **Models.** Runs before 13:10 on 2026-11-11 used the strong model only for the manager of the 1.x pipeline and the campaign reporter (ADR-032). Later runs also use it for any answer longer than qwen's per-request cap (ADR-035).
