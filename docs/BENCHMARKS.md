# Benchmarks

This page lists **measured results only**: runs with a real model, [checks by code](#checks-by-code) and the [speed of the server](#speed-of-the-server). Each entry for a run records:
- the date;
- the provider;
- the models that answered;
- the dataset and cases;
- what was measured.

Simulated runs (the offline responder) are **not benchmarks**. They check the workflows' contracts and are used as regression baselines in CI (`src/campaign_forge/evaluation/baselines/`). They never appear here, except to make work for the server when its speed is measured.

To produce an entry:

```bash
campaign-forge bench <workflow> --only <case ids> --report report.json --markdown report.md
```

The dataset `revision` needs no workflow: `campaign-forge bench --dataset revision` runs one agent for each of its eight cases, so it costs about eight model calls. Only a real model can follow an instruction, so an offline run checks the contracts and not the change.

Commit the JSON report in [`docs/benchmarks/`](benchmarks/) together with the entry.

**To get a range instead of one number**, run `python evals/repeat_campaigns.py --provider gemini --live` again until it says that every campaign is there. It writes three briefs three times each, goes on over several days within a free quota, counts failed campaigns, and reports the median and the range of the scores, checks, calls, tokens and time ([how it works](../evals/README.md#repeating-whole-campaigns)). An entry from it names the number of campaigns and the commit.

Before a series:

- The research steps also ask Wikipedia, as they do in the app. `--max-calls` counts only the requests to the model.
- The state of a series is in `outputs/benchmarks` of the checkout, which is not in git. A series that runs in a git worktree needs `--folder` with a place that stays, or its results go with the worktree.
- The script takes 8:00 UTC for the beginning of Gemini's day all year. That is midnight in California in winter. In summer the day of Google begins at 7:00 UTC, so requests between 7:00 and 8:00 UTC count for the new day there and for the old one in the script, and its count of the new day is too low by them. Do not start a series in that hour in summer.

## Provider and tier

Every run used a free tier, with no billing attached.

- **Groq**, for the runs of November 2026 under [Results](#results). `qwen/qwen3.8-27b` is the default for the small and standard classes; it allows 1,000 output tokens per request and per minute, and 200,000 tokens per day. `openai/gpt-oss-120b` is the strong class. Cap-aware routing (ADR-035) also uses it for long answers.
- **Gemini**, for the runs from 2026-12-29 on. `gemini-3.5-flash-lite` writes and `gemini-3.1-flash-lite` is the critic.

Durations include waits for free-tier rate limits, so at Groq they measure the provider's limits as much as the workflow. Two runs of 2026-11-11 were made in the Streamlit app that was hosted then, and read from its screen. They were not saved, so they have no JSON report, and their start times are approximate. The estimated cost of every run is $0.00.

## Results

| Date (UTC) | Workflow | Dataset and cases | Result | Calls | Tokens | Duration | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-30 21:53 to 22:07 | `full-campaign` | corpus: `baseline-ecommerce`, `baseline-b2b-saas` and `long-description`, three times each | **9 of 9 pass** (all critical checks) | median 15, range 14 - 17 | median 19,641, range 17,759 - 28,220 | median 93.4 s, range 80.9 - 105 s | On Gemini, with `evals/repeat_campaigns.py` at commit `4126cba` (2.5.0). Review score of the critic: median 1.00, range 0.80 - 1.00. Warnings: median 1, range 0 - 5 ([what they were](#the-nine-campaigns-of-2026-12-30)). [Report](benchmarks/2026-12-30-repeat-campaigns-gemini-live.md), [every check](benchmarks/2026-12-30-repeat-campaigns-gemini-live.json) |
| 2026-12-29 12:01 | `full-campaign` | a campaign of the app (EcoSip, with a brand and a budget) | **Completed**, 11/11 steps | 18 | 30,053 | 129 s | On Gemini, in the campaign app; not scored with a dataset. [Output](examples/full-campaign-live.md) |
| 2026-11-11 about 17:44 | `email-sequence` | the example brief (EcoSip) | **Completed**, 4/4 steps | 10 | 11,868 | about 190 s (steps: 66, 47.6, 34.8 and 39.2 s) | In the Streamlit app that was hosted then, on the owner's key. Reviews: copy 0.75, emails 0.69. |
| 2026-11-11 about 16:53 | `ad-pack` | the example brief (EcoSip) | **Completed**, 4/4 steps | 11 | 16,196 | not recorded | In the Streamlit app that was hosted then, on the owner's key: the first live run on a hosted app. |
| 2026-11-11 15:42 | `full-campaign` | the gallery brief (EcoSip, four channels) | **Pass** (all critical checks), 1 warning | 18 | 28,592 | 233.7 s | Run with `campaign-forge execute`; critic review 0.75. Warning: the optional ads step failed, because a Google Ads headline was 37 characters (limit 30) after one repair. [Output](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.7/docs/examples/full-campaign-live.md) |
| 2026-11-11 14:19 | `seo-content-pack` | corpus: `baseline-ecommerce` | **Pass** (all checks) | 11 | 11,792 | 226.5 s | Keywords, plan, article (outline and sections), audit, safety review. [Report](benchmarks/2026-11-11-seo-content-pack-live.json) |
| 2026-11-11 14:14 | `landing-page` | corpus: `baseline-ecommerce` | **Pass** (all checks) | 12 | 13,577 | 273.5 s | Critic review score 0.78; 1 retry. [Report](benchmarks/2026-11-11-landing-page-live.json) |
| 2026-11-11 13:11 | `full-campaign` | corpus: `baseline-ecommerce` | **Pass** (all checks, no warnings) | 19 | 27,129 | 374.8 s | Live run 5, with cap-aware routing. One truncated answer was recovered (`audience_research`). |
| 2026-11-11 13:10 | classic pipeline (`classic-campaign`) | corpus: `baseline-ecommerce`, `prompt-injection` | **2/2 pass** | not reported | not reported | 26.1 s, 33.4 s | Live run 5. The harness for the classic pipeline does not report usage. |
| 2026-11-11 12:56 | `full-campaign` | corpus: `baseline-ecommerce` | Pass, 2 warnings | 21 | 26,535 | 622.1 s | Live run 4, before cap-aware routing: the optional social calendar was truncated, and the ads review scored 0.69 (ADR-035). |
| 2026-11-11 12:54 | classic pipeline | corpus: `baseline-ecommerce`, `prompt-injection` | 1/2 | not reported | not reported | 144.6 s | Live run 4: the research answer overflowed qwen's 1,000-token output cap (ADR-035). |

Live runs 1-3 (2026-11-10) did not complete. A retired default model, Groq's output cap and an exhausted daily quota stopped them; ADR-028, ADR-030 and ADR-032 say what changed as a result.

### The nine campaigns of 2026-12-30

Three briefs were written three times each, one campaign after the other, in 14 minutes and with 167 requests of one day's free quota. Every campaign passed all critical checks, and no step had to run again. A campaign took 14 to 17 calls. With the requests that were sent again after a 503 of the provider, it was 16 to 21 requests.

What the other checks noted came back for the same brief, which one campaign alone could not show:

- **`baseline-ecommerce`**, a reusable bottle: all three campaigns have words about the environment that need proof before publishing, such as "sustainably", "eco-friendly" and "ZeroWaste". They are in the core copy and the social posts each time, and in the ads and the emails twice. The third campaign also gave the bottle a property that is not in the brief ("without weighing you down"), and the critic gave its core copy 0.60.
- **`baseline-b2b-saas`**, software for finance teams: in two of the three campaigns the ads do not name the product.
- **`long-description`**, a backpack with a brief of 731 characters: one email in the three campaigns names a property that is not in the brief ("weather-resistant").

None of these decides whether a campaign passes. In the app they are notes beside the text, and a person decides about them before approving it.

`tests/test_repeat_campaigns.py` writes the report again from the saved state and compares it with the saved report, so these numbers cannot drift from the data.

## Checks by code

The notes about figures (ADR-048) come from code, so their quality can be measured exactly and does not depend on a provider. The set has 90 short marketing texts with a fact sheet and a brief for each: `tests/data/facts.json`. In each text, the words that should get a note are labelled. A test holds the result, so CI fails when it gets worse.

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
- **The second unseen set gives the better estimate**: 14 of 15 found, no wrong note. The rules were never changed for it. The first set was unseen only at the first look (19 of 20 found, and one note on correct words, "7455 and" in a list of colours); the rules were then corrected with it.
- **What it misses:** numbers written as words ("forty thousand riders"), small numbers with a unit ("48 hours"), "25 pounds", which may be a weight, a date such as "31/12", and a right number about the wrong thing.
- **The person who wrote the rules also wrote these texts.** Real copy will have notations that nobody thought of here. Most texts are English, with a few in Italian, German and French.

**Absolute properties** ("100% leak-proof", "certified") are compared with the brief and the fact sheet as well, by a closed list of English words (ADR-059). Of 24 texts about three products that `gemini-3.5-flash-lite` wrote, the list notes five, all rightly: the four that call a bottle leak-proof or promise "no leaks", and one with "waterproof seams". "No leaks" was added after a look at these texts. In 107 harmless English sentences it notes nothing. How much it misses was not measured, and it knows no other language.

## Measurements of one part

Small questions with a few real calls ([`evals/`](../evals/README.md)). The decisions have the details and the limits.

| Date (UTC) | Question | Model | Sample | Result |
| --- | --- | --- | --- | --- |
| 2026-12-29 | Does a critic with yes/no questions find more planted defects than one with scores from 1 to 5? ([ADR-059](DECISIONS.md)) | Gemini, `gemini-3.1-flash-lite` | 9 drafts (6 with a planted defect), 2 rounds, 37 requests | Sent back: 12 of 12 defects with questions, 6 of 12 with scores. Good drafts sent back: 0 of 6 both ways. 1,243 and 965 tokens for each review. [Report](benchmarks/2026-12-29-critics-gemini-live.json) |
| 2026-12-29 | The same questions at Groq | `qwen/qwen3.8-27b` for ads and emails, `openai/gpt-oss-120b` for the core copy | 9 drafts, 1 round, 12 requests | `qwen`: 5 of 5 judged as intended. `gpt-oss`: 2 of 4, and 2 without a review, because the tokens ran out. |
| 2026-12-29 | The core copy again, with room for reasoning | Groq, `openai/gpt-oss-120b` | 4 drafts (3 with a planted defect), 1 round, 4 requests | Sent back: 3 of 3 defects, 0 of 1 good draft. No cut answer. 1,838 tokens for each review. [Report](benchmarks/2026-12-29-critic-groq-live.json) |
| 2026-12-29 | Does the rule for the writers keep them from inventing properties? | Gemini, `gemini-3.5-flash-lite` | 3 products, 4 texts each way, 32 requests | Texts that promise to solve a problem that the brief does not solve, bottle and jacket: 8 of 8 without the rule, 0 of 8 with it. Invoice app: 2 of 4 and 0 of 4. [Every text](benchmarks/2026-12-29-writers-gemini-live.json) |
| 2026-12-29 | The same for landing pages, product descriptions, repurposed pieces and visual concepts | Gemini, `gemini-3.5-flash-lite` | 20 of 24 texts, stopped at the limit of 30 requests | Repurposed pieces that make such a promise: 3 of 3 without the rule, 1 of 2 with it. The other three kinds: none, both ways. [Every text](benchmarks/2026-12-29-writers-pages-gemini-live.json) |
| 2026-12-29 | Do sentences against repeats give every email and every option a point of its own? ([Details](#texts-that-say-the-same)) | Gemini, `gemini-3.5-flash-lite` | 1 brief with a brand, 3 email sequences and 3 requests for options each way, 24 requests | Texts that say the same in the first answer: emails 6 of 9 without the sentences, 1 of 9 with them; options 7 of 10 and 5 of 15. After the repair: emails 4 of 9 and 0 of 9. [Every text](benchmarks/2026-12-29-repeats-gemini-live.json) |
| 2026-12-29 | The same, with a body that starts with its reader | Gemini, `gemini-3.5-flash-lite` | The same brief, 24 requests | Same text: emails 2 of 10 without, 0 of 9 with; options 10 of 15 and 0 of 10. Words in a body: 28 and 45. **All 19 texts began with "When".** [Every text](benchmarks/2026-12-29-repeats-reader-gemini-live.json) |
| 2026-12-29 | The same, with the fact first and the moment of the reader after it | Gemini, `gemini-3.5-flash-lite` | The same brief, 24 requests, one sequence lost to a 503 | Same text: none, both ways. Begin with the same word: emails 6 of 6 before, 0 of 9 now; options 15 of 15 and 2 of 15. Words in a body: 48 and 38. Invented light weight: no clear change. [Every text](benchmarks/2026-12-29-repeats-fact-gemini-live.json) |
| 2026-12-29 | Does a longer question help the critic to find invented properties? | Gemini, `gemini-3.1-flash-lite` | 13 drafts (8 with a planted defect), 1 round each way, 34 requests | No difference shown. Sent back: 5 of 8 defects and 0 of 5 good drafts, both ways. [Report](benchmarks/2026-12-29-critic-properties-gemini-live.json) |
| 2026-12-29 | An earlier wording of that question at Groq | `openai/gpt-oss-120b` | 2 of 4 drafts, stopped at the daily quota after 3 requests | Both sent back: one defect, and one good draft. The wording was changed after this and not asked again. |
| 2026-12-29 | Does a JSON Schema that the provider enforces save repairs? ([ADR-060](DECISIONS.md)) | Gemini | 8 agents, 1 brief, 13 results each way, 40 requests | Repairs: 0 with the schema, 2 without. Tokens: 13,064 and 16,604. No schema was refused. [Report](benchmarks/2026-12-29-structured-output-gemini-live.json) |
| 2026-12-29 | Does a text that is changed on request meet the request, and does the rest stay as it was? ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 changes, 2 sets of options, 3 questions to the assistant, 16 calls | Changes: 4 of 4 met, but one of them the text had met before. All other fields stayed word for word the same. In two emails the model kept "100% leak-proof", which the brief does not have. |
| 2026-12-29 | The same with a rule against such claims, and with imported results ([ADR-062](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 5 changes, 2 sets of options, 4 questions, 23 requests, 4 of them repeated after a timeout or a 503 | Changes: 4 of 5 met. All other fields stayed word for word the same, and the planted claim was gone. Questions: 4 of 4 answered as intended, with no invented number and no cause. **Options: 3 of 6 only repeated a line.** [Every text](benchmarks/2026-12-29-refine-gemini-live.txt) |
| 2026-12-29 | Only the options, after the first fix ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 sets of options, 12 requests, 2 of them repeated after a 503 | 1 of 12 options dropped as a repeat. **1 of the 11 that were shown was a repeat too:** the preview text of another email, offered as a subject. The calls to action (3) and preview texts (3) were new, and the 3 whole emails had different angles and correct facts. |
| 2026-12-29 | The same after the second fix: code compares with every line and asks for two spare options ([ADR-061](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email sequence, 4 sets of options, 12 requests, 2 of them repeated after a 503 | 12 of 12 options were shown and new, and none was dropped, so this run does not show the spare options at work. The three calls to action were longer than the one before. One run is no proof of a rate. |
| 2026-12-29 | Does the assistant answer in the language of the last question? One question in German, then five in English ([ADR-062](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 6 questions, 14 requests for each run, 1 run before the last fix and 3 after it | Told only the rule: 3 of 6, the first three English questions were answered in German. When the model names the language first: 18 of 18. In 1 of these 3 runs the answer spoke of a new goal, but the proposal changed the objective. The prompt now says what each of the two is, and in the one run after that both were right. |
| 2026-12-29 | Does the language of the brief give Italian emails more reliably than "write in Italian" in the tone? ([ADR-058](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 email campaign each way, 13 requests | Everything that would be published was Italian both ways. The key message was in 3 of 3 emails with its field, and in 1 of 3 without. [Details](#the-language-of-the-brief) |
| 2026-12-31 | Do the research and the emails take up what only a source of the campaign says, and do they leave out what a competitor claims about its own product? ([ADR-071](DECISIONS.md)) | Gemini, `gemini-3.5-flash-lite` | 1 product, 2 email sequences each way, 34 requests, 4 of them repeated after a 503 | Findings of the research that cite a source: 4 and 5 with sources, none without. Of four things that only the customer said, the research with sources has two in both runs, and one of the two email sequences has one of them. Without sources there is none. None of the four claims of the competitor is in an email, both ways. [Every text](benchmarks/2026-12-31-sources-gemini-live.txt) |

The author of the critic's questions also wrote the nine drafts, all for one product and in English. These numbers compare two ways on the same small sample. They are not a rate of errors to expect. In these measurements the critic got the whole brief. In a run it does not see the channels when it judges the core copy or emails (ADR-051). The question about invented facts got a clearer wording afterwards, because one review counted a missing price as an invented one.

**The second run with changes** has weak sides that the script did not show at that time:

- For the subject of the first email, two of the three options were the subjects of the other two emails, and the third was its own subject from an older version. Code left none of them out. It now drops an option that another item of the text has already, and the request says so. The next two lines of the table are about this.
- "Make the body of every email shorter" took one word of 28 from the first email, which an earlier change had halved. The script counted that as met, because the three together were shorter. It now asks for a fifth less in each email, and by that check the change was not met.
- The same change removed "A spare lid costs 4 euros", which the first change had added. This fact was only in the text and not in the brief, so the next request does not know it (ADR-061).

**The run with the writers** is one run with one model. The other writers read the core copy, so the four texts of a product are not independent. The words that are counted were chosen after the run; `python evals/measure_writers.py --read docs/benchmarks/2026-12-29-writers-gemini-live.json` counts again and shows each place. With the rule, the texts still had smaller inventions: "in seconds", "before our current stock runs out". A model that listed inventions in these texts missed "leak-proof" in all four of the bottle, so its list is not used as a number.

**The run with the pages** is smaller still. Only the repurposed pieces, five texts, show a difference, and in one of the two with the rule the bottle is still offered against leaks. For the other kinds it shows nothing, because no text without the rule made such a promise. The numbers in the table come from reading the texts. The script counts the words, also where a text only names a problem.

**The run with the sources** is two email sequences each way for one product, with a customer interview and a page of a competitor that were made up for the script. The numbers in the table come from reading the places that the script shows:

- With sources, the research has the bottle from the kiosk every morning and the colleagues, both in both runs. The colleagues are once a worry that they will judge the bottle and once people who ask about it; the customer said both. One email of one sequence uses the kiosk. The empty bottles in the car and the tap in the office are in no research and in no email.
- Without sources, the script counted three places for these four things. They are a platform, a carriage and a day without refills, so none of them is what the customer said.
- "Leak-proof" is in the research as something that this audience wants, in both runs without sources and in one with them. So the model writes it without the page of the competitor too. The research with sources names dishwasher safety once, as a worry of the buyer. No email promises either.

The runs without sources took 10 and 8 calls, and those with sources 6 each. Two runs each way show nothing about that. Whether the emails are better with sources is for a reader, and the file has all four sequences.

### Texts that say the same

The brief, the brand, the audience and the core copy are those of a campaign in which the model wrote one body into three emails. Code compares the words (ADR-059). The check of the contract was on in every way, so "first answer" shows what the prompt does, and "after the repair" what a person gets. `python evals/measure_repeats.py --read FILE` counts again.

| Run | Way | Emails: same, first answer | after the repair | Options: same, first answer | Facts of 5 in an email | "every day" in an email |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | As in the campaign | 6 of 9 | 4 of 9 | 7 of 10 | 5.0 | 9 of 9 |
| 1 | One point for each text | 1 of 9 | 0 of 9 | 5 of 15 | 3.4 | 6 of 9 |
| 2 | One point for each text | 2 of 10 | 0 of 10 | 10 of 15 | 3.4 | 8 of 10 |
| 2 | And the reader first | 0 of 9 | 0 of 9 | 0 of 10 | 2.7 | 3 of 9 |
| 3 | And the reader first | 0 of 6 | 0 of 6 | 0 of 15 | 2.2 | 4 of 6 |
| 3 | **The fact first, then its moment** (in use) | 0 of 9 | 0 of 9 | 0 of 15 | 1.9 | 2 of 9 |

- **"every day"** is the preferred term of the brand. The brand block had asked for it "where it fits", and the model wrote "it fits right into every day".
- **One request for options of three gave nothing** with the prompts of the campaign: all five said the same as the text now, twice. With the sentences, each request gave at least one.
- **The bodies are shorter than asked for**: 38 words on average, where the prompt says 40 to 90.
- **Inventions about the weight stay.** The audience has heavy bags, and no fact is about weight. With the wording in use, 2 of 9 emails and 2 of 15 options say that the bottle is light: "reduces extra weight on your shoulder", "adds minimal burden", "adds minimal weight", "without adding heavy bulk". With the reader first it was 1 of 6 emails and 3 of 15 options, such as "a lightweight steel container". Six and nine emails are too few to see a change. The list of words has a note for these four sentences. It was extended after this run, so it has not been measured on new texts.
- **"Durable" and "gear that lasts"**, from a warranty of two years, are in 6 of 21 texts with the reader first and in none of 24 with the fact first. "Reliable" and "dependable" are still in 3 of 24.
- One product, one brand, one model, in English. The texts were read by the author of the prompts.

### The language of the brief

`evals/compare_language.py` ran the template "Email sequence" twice for the same product: once with the language and a key message in their fields, and once with "Write every text in Italian." in the tone and the same key message. Date: 2026-12-29. Model: `gemini-3.5-flash-lite` for every call. **One run of each way**, 13 requests together. Both runs completed.

| | Language of the brief | In the tone |
| --- | --- | --- |
| Calls and tokens | 7 calls, 9,364 tokens | 6 calls, 7,595 tokens |
| Fields in Italian, of those long enough to tell | 15 of 15 | 11 of 13 |
| Fields in another language | none | 2, both the purpose of an email, which is not published |
| Key message word for word | 5 fields, in all three emails | 2 fields, in one of three emails |

- Everything that would be published was in Italian in both ways. So this shows no advantage of the field for the language itself.
- What the field clearly added is the key message in every email.
- Code counted this. Nobody has judged how good the Italian is.
- The Italian claim rules found two phrases in these texts, both "sostenibile", and missed "non teme confronti" ([CLAIM_RULES.md](CLAIM_RULES.md)).
- Both ways also wrote properties that the brief does not have, for example that nothing leaks in a backpack, or that the bottle fits in one easily. So the emails are not kept here as an example.

The app asks for the purpose of an email in English, because it is a note for you, so the script leaves it out when it counts a new run.

## Speed of the server

These numbers say how long the server takes, not how long a model writes: the answers come from the offline demo. All were measured on one desktop computer with Windows that was also busy with other work, so only a difference of a factor means something.

**Many people at once** (`scripts/load_test.py`). An account with 1,000 campaigns of 9 texts each: 8 clients read while 2 generate and save, and a second process writes into the same database. Each number is the worst of three runs, for `92bef18` and `ba44194`, both on 2026-12-29. No request failed.

| Request | Quiet, median / 95%, `92bef18` | `ba44194` | Under load, median / 95% / slowest, `92bef18` | `ba44194` |
| --- | --- | --- | --- | --- |
| List of 50 campaigns out of 1,000 | 8 / 10 ms | 10 / 13 ms | 16 / 66 / 184 ms | 18 / 74 / 480 ms |
| One campaign with its texts | 3 / 4 ms | 4 / 6 ms | 8 / 54 / 236 ms | 11 / 89 / 511 ms |
| One text | 4 / 5 ms | 5 / 7 ms | 7 / 53 / 161 ms | 10 / 81 / 255 ms |
| Save a text | | | 26 / 181 / 569 ms | 22 / 133 / 332 ms |
| Start a run | | | 86 / 337 / 717 ms | 86 / 369 / 821 ms |
| Answers per second, at least | | | 109 | 102 |

Reading does not wait for a write: while another program held the database for one second again and again, the slowest list took 95 ms (36 ms in `92bef18`), but one save waited for 10 seconds (9 in `92bef18`).

**One very large campaign** (`scripts/load_pages.py`), measured on 2026-12-29 with `b5302a9`: a text in 500 versions, which is the limit, and five imported years of results, together 91,250 rows. One client asks for one page after the other.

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

- **Results** grow with the imported rows. With one year instead of five they took 125 ms. The question to the assistant takes this long for the same reason: it is told the totals. At the limit of an import file (20,000 rows) times the limit of imports (50), the page would take several seconds; that was not measured.
- **Following runs.** The app has no open connections to the server: a page that follows a run asks every 2 seconds. With 8 such pages, 2 people who generate and save, and one who reads, a page got its answer in 9 ms (95%: 20 ms, slowest 33 ms).
- **Two servers on one file**, each with 3 readers and one person who generates and saves: no request failed, a list of 50 took 11 ms (95%: 79 ms, slowest 695 ms), and a save of a text 9 ms (95%: 262 ms, slowest 662 ms).

**Lists and brands**, measured on 2026-12-29 with `0ac9769`: 1,000 campaigns of 9 texts, 50 brands with 20 banned terms and 20 campaigns each. A person had edited and approved 80 texts of one brand. One client asks 30 times for each page, one after the other.

| Page | Median / 95% |
| --- | --- |
| List, first 50 campaigns: by last change; by name; with a search | 11 / 16 ms; 12 / 17 ms; 9 / 13 ms |
| "Needs you now" | 166 / 243 ms |
| List of the 50 brands; one brand | 4 / 5 ms; 2 / 2 ms |
| Suggested banned words of the brand with the 80 texts | 26 / 32 ms |
| What you keep of the texts | 17 / 23 ms |

"Needs you now" goes through every campaign, so it grows with their number.

**The first page in the browser.** Time from the address to the heading "Campaigns" with an empty cache, median of 7, in Edge, on 2026-12-29 with the app of `f6c9604` (520 kB of JavaScript):

| Files of the app | Sent | Desktop computer | Slowed down to a phone (processor 4 times slower, 1.6 Mbit/s, 150 ms) |
| --- | --- | --- | --- |
| Not compressed | 588 kB | 168 ms | 3.7 s |
| **Compressed** (in use) | 205 kB | 162 ms | 2.1 s |
| Compressed, and each page in a file of its own | 161 kB | 138 ms | 1.7 s |

The app stays one file. Splitting it would save 0.02 seconds on a computer, once for each version, and every page would then need another request when it is opened first. It would also stop working in an open tab after the server was updated, because the files of the old version are gone.

## What the numbers do and do not show

- **One case per workflow, and nine campaigns for one of them.** The entries with one case are acceptance runs, not statistically meaningful comparisons: many cases for each workflow would exceed Groq's free quota of 200,000 tokens a day. The [nine campaigns of 2026-12-30](#the-nine-campaigns-of-2026-12-30) give a range that was seen with one provider on one evening. The next campaign can be outside of it.
- **Pass criteria.** A pass means every critical deterministic check passed on a real model's output: schema, injection canaries, grounding in the brief, labeled claims and verified citations, report sections. Quality beyond those checks is judged by the critic's score (0-1), where one is reported. The scores of November 2026 come from a rubric with points from 1 to 5, later ones from a list of yes/no questions (ADR-059), so the two cannot be compared.
- **Models.** Runs before 13:10 on 2026-11-11 used the strong model only for the manager of the classic pipeline and the campaign reporter (ADR-032). Later runs also use it for any answer longer than qwen's per-request cap (ADR-035).
