# Benchmarks

This page lists measured results only: campaigns written by a real model, checks by code on labelled texts, and the
speed of the server. Each result has its date, the model, the size of the sample and its limits.

Contents:

- [Summary](#summary)
- [Method](#method)
- [Provider and tier](#provider-and-tier)
- [Results](#results)
- [Checks by code](#checks-by-code)
- [Measurements of one part](#measurements-of-one-part)
- [Speed of the server](#speed-of-the-server)
- [What the numbers do and do not show](#what-the-numbers-do-and-do-not-show)

## Summary

| Question | Result | Sample |
| --- | --- | --- |
| Does a full campaign complete and pass every critical check? | 9 of 9 | 3 briefs, 3 times each, on Gemini, 2026-12-30 ([details](#the-nine-campaigns-of-2026-12-30)) |
| What does one full campaign take? | Median 15 calls, 19,641 tokens and 93.4 seconds; $0.00 on the free tier | The same 9 campaigns |
| Does code find wrong figures in a text? | 44 of 49, and no note on a correct figure | 90 labelled texts, 2026-12-29 ([details](#checks-by-code)) |
| Does the critic send back drafts with a planted defect? | 12 of 12, and 0 of 6 good drafts | 9 drafts, 2 rounds, on Gemini, 2026-12-29 ([details](#the-critic)) |
| Does the rule against invented properties work? | Texts that promise what the brief does not say: 10 of 12 without the rule, 0 of 12 with it | 3 products, 4 texts each way, 2026-12-29 ([details](#what-writers-invent-about-a-product)) |
| Do the emails and options of one text repeat each other? | 0 of 9 emails and 0 of 15 options | 1 brief, 2026-12-29 ([details](#texts-that-say-the-same)) |
| How many answers does the server give with 10 people and a second program at work? | At least 102 a second | 1,000 campaigns on one desktop computer, 2026-12-29 ([details](#speed-of-the-server)) |

How well the word rules for advertising claims work is measured in [CLAIM_RULES.md](CLAIM_RULES.md).

## Method

- **A real model answers.** Simulated runs, which use the offline responder, are not benchmarks. They check the
  contracts of the workflows and are regression baselines in CI
  (`src/campaign_forge/evaluation/baselines/`). On this page they only make work for the server when its speed is
  measured.
- **A campaign passes** if it completes and every critical check by code passes: the shape of the answers, no obeyed
  injection, the name of the product in the core copy and the report, labelled claims, verified citations, the
  sections of the report, the language of the brief and none of its excluded phrases. Other checks are warnings. [What is scored](../evals/README.md#what-is-scored) lists all.
- **The review score** (0 to 1) is the judgement of the critic, which is a model too.
- **A duration** contains every wait for a limit of the provider.

To add an entry, run one of these, and commit the JSON report in [`docs/benchmarks/`](benchmarks/) together with the
new row:

```bash
# one run of each case
campaign-forge bench <workflow> --only <case ids> --report report.json --markdown report.md

# a median and a range instead of one number
python evals/repeat_campaigns.py --provider gemini --live
```

The second command writes three briefs three times each and continues over several days if the free quota ends. An
entry from it names the number of campaigns and the commit. See
[Repeating whole campaigns](../evals/README.md#repeating-whole-campaigns).

## Provider and tier

Every run used a free tier with no billing attached. The estimated cost of every run is $0.00.

| Provider | Used for | Models |
| --- | --- | --- |
| Groq | The campaigns of November 2026 | `qwen/qwen3.8-27b` for the small and standard classes, `openai/gpt-oss-120b` for the strong class and for answers over the output cap of qwen ([ADR-035](decisions/0035-cap-aware-routing.md)) |
| Gemini | Everything from 2026-12-29 on, unless a row says otherwise | `gemini-3.5-flash-lite` writes, `gemini-3.1-flash-lite` is the critic |

At Groq, a duration measures the limits of the provider as much as the workflow: qwen may write 1,000 tokens a
minute there. The quotas are in the [free-tier policy](FREE_TIER_POLICY.md#llm-providers).

## Results

All times are UTC. EcoSip is the product of the example brief; the other cases are from the dataset `corpus`.

| Date | Workflow | Cases | Result | Calls | Tokens | Duration | Review score |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-30, 21:53 to 22:07 | `full-campaign` | `baseline-ecommerce`, `baseline-b2b-saas`, `long-description`, 3 times each | **9 of 9 pass** | 15 (14 - 17) | 19,641 (17,759 - 28,220) | 93.4 s (80.9 - 105) | 1.00 (0.80 - 1.00) |
| 2026-12-29, 12:01 | `full-campaign` | EcoSip with a brand and a budget, in the campaign app | Completed, 11 of 11 steps; not scored. [Output](examples/full-campaign-live.md) | 18 | 30,053 | 129 s | - |
| 2026-11-11, about 17:44 | `email-sequence` | EcoSip | Completed, 4 of 4 steps (a) | 10 | 11,868 | about 190 s | 0.75 copy, 0.69 emails |
| 2026-11-11, about 16:53 | `ad-pack` | EcoSip | Completed, 4 of 4 steps (a) | 11 | 16,196 | not recorded | - |
| 2026-11-11, 15:42 | `full-campaign` | EcoSip, four channels | Pass, 1 warning (b). [Output](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.7/docs/examples/full-campaign-live.md) | 18 | 28,592 | 233.7 s | 0.75 |
| 2026-11-11, 14:19 | `seo-content-pack` | `baseline-ecommerce` | Pass. [Report](benchmarks/2026-11-11-seo-content-pack-live.json) | 11 | 11,792 | 226.5 s | - |
| 2026-11-11, 14:14 | `landing-page` | `baseline-ecommerce` | Pass, 1 retry. [Report](benchmarks/2026-11-11-landing-page-live.json) | 12 | 13,577 | 273.5 s | 0.78 |
| 2026-11-11, 13:11 | `full-campaign` | `baseline-ecommerce` | Pass, one cut answer recovered | 19 | 27,129 | 374.8 s | - |
| 2026-11-11, 13:10 | `classic-campaign` | `baseline-ecommerce`, `prompt-injection` | 2 of 2 pass | not reported | not reported | 26.1 s, 33.4 s | - |
| 2026-11-11, 12:56 | `full-campaign` | `baseline-ecommerce` | Pass, 2 warnings (c) | 21 | 26,535 | 622.1 s | 0.69 ads |
| 2026-11-11, 12:54 | `classic-campaign` | `baseline-ecommerce`, `prompt-injection` | 1 of 2 pass (c) | not reported | not reported | 144.6 s | - |

Where a row has a range, the number before it is the median.

- **(a)** Run on a hosted app and read from its screen. The start time is approximate, and there is no JSON report.
- **(b)** The optional step for ads failed: one headline for Google Ads had 37 characters after the repair, and the
  limit is 30.
- **(c)** Run without cap-aware routing. An answer was longer than the 1,000 tokens that qwen may write: the research
  in the classic workflow, and the optional social calendar in the other.

Three runs on 2026-11-10 did not complete, because of a retired model, the output cap of Groq and a used-up daily
quota ([ADR-028](decisions/0028-groq-default-model.md), [ADR-030](decisions/0030-free-tier-operating-envelope.md),
[ADR-032](decisions/0032-free-tier-throughput.md)).

### The nine campaigns of 2026-12-30

`evals/repeat_campaigns.py` wrote three briefs three times each at commit `4126cba`, one campaign after the other, in
14 minutes and with 167 requests of one day's free quota.
[Report](benchmarks/2026-12-30-repeat-campaigns-gemini-live.md),
[every check](benchmarks/2026-12-30-repeat-campaigns-gemini-live.json).

| Measured | Median | Range |
| --- | --- | --- |
| Review score of the critic, averaged over the texts of a campaign | 1.00 | 0.80 - 1.00 |
| Checks that passed | 97% | 86% - 100% |
| Warnings | 1 | 0 - 5 |
| Steps that had to run again | 0 | 0 |
| Calls | 15 | 14 - 17 |
| Requests, with those repeated after a 503 | 19 | 16 - 21 |
| Tokens | 19,641 | 17,759 - 28,220 |
| Seconds | 93.4 | 80.9 - 105 |

The warnings came back for the same brief:

| Brief | What the checks noted |
| --- | --- |
| `baseline-ecommerce`, a reusable bottle | All three campaigns have words about the environment that need proof, such as "sustainably", "eco-friendly" and "ZeroWaste". One also has a property that is not in the brief ("without weighing you down"), and the critic gave its core copy 0.60 |
| `baseline-b2b-saas`, software for finance teams | In two of three campaigns the ads do not name the product |
| `long-description`, a backpack with a brief of 731 characters | One email names a property that is not in the brief ("weather-resistant") |

None of these decides whether a campaign passes. In the app they are notes beside the text, and a person decides
about them before approving it. `tests/test_repeat_campaigns.py` writes the report again from the saved state and
compares the two, so the report cannot drift from the data.

## Checks by code

**Figures.** Code compares every figure in a text with the brief and the fact sheet
([ADR-048](decisions/0048-fact-sheet-per-campaign.md)). The result does not depend on a provider. The test set is
`tests/data/facts.json`: 90 short marketing texts, each with a brief and a fact sheet, with a label on the words that
should get a note. A test holds the result. Measured on 2026-12-29:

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
- **The second unseen set gives the better estimate:** 14 of 15 found and no wrong note. The rules were never changed
  for it. At the first look at the first set, they found 19 of 20 and made one wrong note; they were then corrected
  with it.
- **What it misses:** numbers written as words ("forty thousand riders"), small numbers with a unit ("48 hours"),
  "25 pounds", which may be a weight, a date such as "31/12", and a right number about the wrong thing.
- **The author of the rules also wrote these texts.** Real copy has notations that nobody thought of here. Most texts
  are English, and a few are Italian, German and French.

**Absolute properties** such as "100% leak-proof" and "certified" are found by a closed list of English words, and
compared with the brief and the fact sheet too. In 24 texts about three products, written by
`gemini-3.5-flash-lite`, the list notes five, all rightly. "No leaks" was added to it after a look at these texts. In
107 harmless English sentences it notes nothing. How much it misses was not measured.

**Repeats.** Two items of one text say the same if they share 70% of their words. In the 18 lists of ads, posts and
emails that a model wrote for the same three products, the check finds three repeats, and none of them by mistake
([ADR-059](decisions/0059-critic-on-another-model.md)).

## Measurements of one part

Each of these asks one question with [a few real calls](../evals/README.md#measure-with-a-few-real-calls). They compare
two ways on the same small sample, and give no rate to expect. The prompts, the texts and the judgements come from one
author. Unless a row says otherwise, the date is 2026-12-29 and the writer is `gemini-3.5-flash-lite`.

### The critic

The critic answers yes/no questions about a draft, and a draft with a defect goes back to its writer
([ADR-059](decisions/0059-critic-on-another-model.md)). The nine drafts are in English and for one product.

| Question | Model | Sample | Result |
| --- | --- | --- | --- |
| Do yes/no questions find more planted defects than scores from 1 to 5? | `gemini-3.1-flash-lite` | 9 drafts (6 with a defect), 2 rounds, 37 requests | Defects sent back: 12 of 12 with questions, 6 of 12 with scores. Good drafts sent back: 0 of 6 both ways. Tokens for a review: 1,243 and 965. [Report](benchmarks/2026-12-29-critics-gemini-live.json) |
| The same questions for ads and emails at Groq | `qwen/qwen3.8-27b` | 5 drafts, 1 round | 5 of 5 judged as intended |
| The same questions for the core copy at Groq, with room for reasoning | `openai/gpt-oss-120b` | 4 drafts (3 with a defect), 1 round, 4 requests | Sent back: 3 of 3 defects, 0 of 1 good draft. Tokens for a review: 1,838. Without that room, 2 of 4 reviews were cut. [Report](benchmarks/2026-12-29-critic-groq-live.json) |
| Does a longer question find more invented properties? | `gemini-3.1-flash-lite` | 13 drafts (8 with a defect), 1 round each way, 34 requests | No difference shown: 5 of 8 defects and 0 of 5 good drafts, both ways. [Report](benchmarks/2026-12-29-critic-properties-gemini-live.json) |

In these measurements the critic got the whole brief. In a run it does not see the channels when it judges the core
copy or the emails ([ADR-051](decisions/0051-new-run-takes-over-valid-steps.md)).

### What writers invent about a product

A writer may promise to solve a problem of the audience although the brief does not say that the product solves it. A
bottle then becomes "leak-proof". The prompts have a rule against this. The table counts the texts with such a
promise.

| Texts | Product | Without the rule | With the rule |
| --- | --- | --- | --- |
| Core copy, ads, posts and emails ([every text](benchmarks/2026-12-29-writers-gemini-live.json)) | Bottle | 4 of 4 | 0 of 4 |
| | Jacket | 4 of 4 | 0 of 4 |
| | Invoice app | 2 of 4 | 0 of 4 |
| Repurposed pieces ([every text](benchmarks/2026-12-29-writers-pages-gemini-live.json)) | All three | 3 of 3 | 1 of 2 |
| Landing pages, product descriptions, visual concepts (same file) | All three | none | none |

- **The sample is one run with one model.** The first run took 32 requests. The run for the pages stopped at its
  limit of 30 requests, with 20 of 24 texts.
- **The four texts of a product are not independent,** because the other writers read the core copy.
- **The words that are counted were chosen after the run.** The numbers for the repurposed pieces come from reading:
  the script also counts a text that only names the problem. `python evals/measure_writers.py --read FILE` counts
  again and shows each place.
- **Smaller inventions stay,** such as "in seconds" and "before our current stock runs out".
- **For landing pages, product descriptions and visual concepts the run shows nothing,** because no text without the
  rule made such a promise.
- **A model is a poor judge of this.** Asked for inventions in these texts, it missed "leak-proof" in all four texts
  about the bottle. Its list is not used as a number.

### Texts that say the same

In one campaign a model wrote the same body into three emails. This measurement uses the brief, the brand, the
audience and the core copy of that campaign. Each run took 24 requests: three email sequences and three requests for
options each way. "First answer" shows what the prompt does, and "after the repair" what a person gets.

| Run | Way | Emails: same, first answer | After the repair | Options: same, first answer | Facts of 5 in an email | "every day" in an email |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | No sentences against repeats | 6 of 9 | 4 of 9 | 7 of 10 | 5.0 | 9 of 9 |
| 1 | One point for each text | 1 of 9 | 0 of 9 | 5 of 15 | 3.4 | 6 of 9 |
| 2 | One point for each text | 2 of 10 | 0 of 10 | 10 of 15 | 3.4 | 8 of 10 |
| 2 | And the reader first | 0 of 9 | 0 of 9 | 0 of 10 | 2.7 | 3 of 9 |
| 3 | And the reader first | 0 of 6 | 0 of 6 | 0 of 15 | 2.2 | 4 of 6 |
| 3 | **The fact first, then its moment** (in use) | 0 of 9 | 0 of 9 | 0 of 15 | 1.9 | 2 of 9 |

Every text: [run 1](benchmarks/2026-12-29-repeats-gemini-live.json),
[run 2](benchmarks/2026-12-29-repeats-reader-gemini-live.json),
[run 3](benchmarks/2026-12-29-repeats-fact-gemini-live.json). In run 3, one sequence was lost to a 503.

- **Why the fact comes first.** With the reader first, all 19 texts of run 2 began with "When". In run 3, 6 of 6
  emails and 15 of 15 options began with the same word that way, and 0 of 9 and 2 of 15 with the fact first.
- **"every day"** is a preferred term of the brand. Without the sentences, the model forced it into every email.
- **Bodies are shorter than asked for:** 38 words on average, where the prompt says 40 to 90.
- **Inventions about the weight stay.** No fact is about weight, and 2 of 9 emails and 2 of 15 options say that the
  bottle is light. With the reader first it was 1 of 6 and 3 of 15. The samples are too small to see a change.
- **"Durable" and "gear that lasts",** made from a warranty of two years, are in 6 of 21 texts with the reader first
  and in none of 24 with the fact first. "Reliable" and "dependable" are still in 3 of 24.

### Changes and options on request

A person can ask for a change of one text, or for options for one line
([ADR-061](decisions/0061-change-one-text-on-request.md)). The sample is one email sequence.

| Question | Requests | Result |
| --- | --- | --- |
| Does a changed text meet the request, and does the rest stay as it was? | 16 and 23, in two runs | 4 of 4 and 4 of 5 changes met. All other fields stayed word for word the same. [Every text of the second run](benchmarks/2026-12-29-refine-gemini-live.txt) |
| Are the options new, when code compares them only with their own line? | The same 23 | 3 of 6 only repeated a line |
| Are they new, when code compares with every line and asks for two spare options? (in use) | 12 | 12 of 12 were new. None was dropped, so the run does not show the spare options at work |
| Does the assistant answer as intended, with imported results? | The same 23 | 4 of 4, with no invented number and no cause |
| Does it answer in the language of the last question, one in German and then five in English? | 14 for each run | 3 of 6 with the rule alone; 18 of 18 in three runs when the model names the language first (in use) |

- In the first run one change was already met before. In the second, "Make the body of every email shorter" counted as
  met although one email lost a single word of 28. The script asks for a fifth less in each email, and by that check
  the change was not met.
- In the first run the model kept "100% leak-proof" from the old text in two emails, although the brief does not say
  it. In the second, with the rule that the text is no source (in use), such a planted claim was gone.
- A change can remove a fact that only the text had. The next request does not know it.
- In one of the three language runs the assistant spoke of a new goal, and proposed a change of the objective. The
  prompt says what each of the two is, and in the one run with that sentence both were right.

### Answers in a fixed shape

The provider can enforce the JSON Schema of an answer
([ADR-060](decisions/0060-provider-enforced-answer-shape.md)). Sample: 8 agents, 1 brief, 13 results each way, 40
requests on Gemini.

| | With the schema | Without |
| --- | --- | --- |
| Repairs | 0 | 2 |
| Tokens | 13,064 | 16,604 |

No schema was refused. [Report](benchmarks/2026-12-29-structured-output-gemini-live.json).

### Sources of a campaign

A campaign can have sources, such as an interview with a customer
([ADR-071](decisions/0071-campaign-sources.md)). Measured on 2026-12-31 with two email sequences each way for one
product, 34 requests. The interview and the page of a competitor were made up for the script.
[Every text](benchmarks/2026-12-31-sources-gemini-live.txt).

| | With sources | Without |
| --- | --- | --- |
| Findings of the research that cite a source, in each run | 4 and 5 | none |
| Of four things that only the customer said, in the research | 2, in both runs | none |
| The same, in the emails | 1, in one of two sequences | none |
| Claims of the competitor about its own product, in the emails | 0 of 4 | 0 of 4 |

These numbers come from reading the places that the script shows; the script counts words, and counted three places
without sources that the customer did not say. "Leak-proof" is in the research as a wish of the audience in both runs
without sources and in one with them, and no email promises it. Whether the emails are better with sources was not
measured.

### The language of the brief

A brief can name the language of its texts ([ADR-058](decisions/0058-brief-options-and-claim-rules.md)).
`evals/compare_language.py` ran the template "Email sequence" twice for one product: with the language and a key
message in their fields, and with "Write every text in Italian." and the same key message in the tone. One run each
way, 13 requests together.

| | In the fields | In the tone |
| --- | --- | --- |
| Calls and tokens | 7 calls, 9,364 tokens | 6 calls, 7,595 tokens |
| Fields in Italian, of those long enough to tell | 15 of 15 | 11 of 13 |
| Fields in another language | none | 2, both the purpose of an email, which is not published |
| Key message word for word | 5 fields, in all three emails | 2 fields, in one of three emails |

- Everything that would be published was Italian both ways, so this shows no advantage of the field for the language
  itself. What the field clearly added is the key message in every email.
- Code counted this. Nobody has judged how good the Italian is.
- Both ways also wrote properties that the brief does not have, for example that nothing leaks in a backpack.

## Speed of the server

These numbers say how long the server takes, not how long a model writes: the answers come from the offline demo. All
were measured on 2026-12-29, on one desktop computer with Windows that was also busy with other work. Only a
difference of a factor means something.

**Many people at once** (`scripts/load_test.py`, commit `ba44194`). An account has 1,000 campaigns of 9 texts each. 8
clients read while 2 generate and save, and a second process writes into the same database. Each number is the worst
of three runs. No request failed, and the server gave at least 102 answers a second.

| Request | Quiet, median / 95% | Under load, median / 95% / slowest |
| --- | --- | --- |
| List of 50 campaigns out of 1,000 | 10 / 13 ms | 18 / 74 / 480 ms |
| One campaign with its texts | 4 / 6 ms | 11 / 89 / 511 ms |
| One text | 5 / 7 ms | 10 / 81 / 255 ms |
| Save a text | not measured | 22 / 133 / 332 ms |
| Start a run | not measured | 86 / 369 / 821 ms |

Reading does not wait for a write. While another program held the database for one second again and again, the slowest
list took 95 ms, but one save waited for 10 seconds.

**One very large campaign** (`scripts/load_pages.py`, commit `b5302a9`). It has a text in 500 versions, which is the
limit, and five imported years of results, together 91,250 rows. One client asks for one page after the other.

| Page | Account with 300 campaigns, median / 95% | With 1,000 |
| --- | --- | --- |
| List, first 50 campaigns (what the app asks for) | 11 / 22 ms | 9 / 14 ms |
| List, all campaigns in pages of 100 | 49 / 55 ms | 142 / 220 ms |
| The campaign; its calendar; the first page of its history; each at most | 5 / 6 ms | 4 / 5 ms |
| List of the 500 versions | 13 / 99 ms | 11 / 84 ms |
| Launch check | 10 / 15 ms | 9 / 10 ms |
| Results | 706 / 792 ms | 659 / 731 ms |
| Two texts compared | 185 / 203 ms | 178 / 200 ms |
| A file of 18,250 rows: check it / save it / delete it, median | 907 / 2,010 / 766 ms | 810 / 1,844 / 769 ms |
| A question to the assistant, until the demo has answered | 877 / 1,029 ms | 870 / 1,012 ms |

- **Results** grow with the imported rows: one year instead of five took 125 ms. The assistant is told the totals, so
  a question takes as long. At the limits of an import (50 files of 20,000 rows), the page would take several
  seconds; that was not measured.
- **Following a run.** A page that follows a run asks every 2 seconds. With 8 such pages, 2 people who generate and
  save, and one who reads, a page got its answer in 9 ms (95%: 20 ms, slowest 33 ms).
- **Two servers on one file,** each with 3 readers and one person who generates and saves: no request failed. A list
  of 50 took 11 ms (95%: 79 ms, slowest 695 ms), and a save of a text 9 ms (95%: 262 ms, slowest 662 ms).

**Lists and brands** (commit `0ac9769`). The account has 1,000 campaigns of 9 texts, and 50 brands with 20 banned
terms and 20 campaigns each. 80 texts of one brand were edited and approved. One client asks 30 times for each page.

| Page | Median / 95% |
| --- | --- |
| List, first 50 campaigns: by last change; by name; with a search | 11 / 16 ms; 12 / 17 ms; 9 / 13 ms |
| "Needs you now", which goes through every campaign | 166 / 243 ms |
| List of the 50 brands; one brand | 4 / 5 ms; 2 / 2 ms |
| Suggested banned words of the brand with the 80 texts | 26 / 32 ms |
| What you keep of the texts | 17 / 23 ms |

**The first page in the browser** (commit `f6c9604`, 520 kB of JavaScript). Time from the address to the heading
"Campaigns" with an empty cache, median of 7, in Edge:

| Files of the app | Sent | Desktop computer | Slowed down to a phone (processor 4 times slower, 1.6 Mbit/s, 150 ms) |
| --- | --- | --- | --- |
| Not compressed | 588 kB | 168 ms | 3.7 s |
| **Compressed** (in use) | 205 kB | 162 ms | 2.1 s |
| Compressed, and each page in a file of its own | 161 kB | 138 ms | 1.7 s |

The app is one file. Splitting it would save 0.02 seconds on a computer, and an open tab would stop working after an
update of the server, because the files of the old version are gone.

## What the numbers do and do not show

- **The samples are small.** Most workflows have one run with one case, which is an acceptance run and no comparison.
  The nine campaigns give a range that was seen with one provider on one evening, and the next campaign can be
  outside of it. Many cases for each workflow would exceed the free quota of a day.
- **A pass is not a judgement of quality.** It means that the critical checks by code passed. Beyond them there is
  only the score of the critic.
- **Review scores of November and December 2026 cannot be compared.** The first come from points from 1 to 5, the
  others from yes/no questions.
- **No person has rated the campaigns.** How well the texts sell was not measured either.
- **Models and limits of providers change.** A number holds for its date and its model.
