# Evaluations

The tests in `tests/` use fake providers, so they cannot show whether a short, huge, non-English or hostile brief
leads to a usable campaign. The scripts in this folder can. Some run without a model and check the workflows, the
others send real requests and measure what a model does.

Contents:

- [Choose a command](#choose-a-command)
- [Run the corpus](#run-the-corpus)
- [Datasets, reports and baselines](#datasets-reports-and-baselines)
- [Measure with a few real calls](#measure-with-a-few-real-calls)
- [Repeating whole campaigns](#repeating-whole-campaigns)
- [What is scored](#what-is-scored)

## Choose a command

| You want to | Use | Real calls |
| --- | --- | --- |
| Check the workflows and the harness, as CI does | `python evals/run_eval.py --offline` | none |
| See whether a model gets through difficult briefs | `python evals/run_eval.py` | Yes, about 20 for each brief with `full-campaign` |
| Compare with a stored baseline, or save a report | `campaign-forge bench` | none with `--offline` |
| Answer one question about a prompt or a model | [A measuring script](#measure-with-a-few-real-calls) | At most 40 |
| Get a median and a range for whole campaigns | `python evals/repeat_campaigns.py` | About 20 for each campaign |
| Measure the word rules for claims | `campaign-forge claims` ([CLAIM_RULES.md](../docs/CLAIM_RULES.md)) | none |

Real calls need the key of a provider in the environment or in `.env`
([provider keys](../docs/CONFIGURATION.md#provider-keys)). Results that count are in
[BENCHMARKS.md](../docs/BENCHMARKS.md).

## Run the corpus

The briefs are in the package, in [`corpus.json`](../src/campaign_forge/evaluation/datasets/corpus.json): normal
cases, a minimal input, non-Latin and emoji text, an oversized description, a long list of channels, an injection
attempt and an ambiguous brief. Each has an `id`, a `category`, and `notes` that say what it stresses. Add a brief
when you find a kind of input that the workflows should handle.

```bash
# without a key: a deterministic responder answers
python evals/run_eval.py --offline
python evals/run_eval.py --offline --workflow full-campaign

# with a real model
python evals/run_eval.py                                      # the whole corpus
python evals/run_eval.py --workflow full-campaign --limit 2   # small
python evals/run_eval.py --report report.json                 # also write a JSON report
```

Without `--workflow`, each brief goes through `CampaignWorkflow`, the classic workflow of four agents. The command
ends with an error if the pass rate is below `--min-pass-rate` (default `0.8`; CI asks for `1.0`).

## Datasets, reports and baselines

`campaign-forge bench` scores a workflow on a dataset with the same checks, and compares the result with a baseline.

```bash
campaign-forge bench full-campaign --offline --only baseline-ecommerce
campaign-forge bench full-campaign --dataset injection --offline
campaign-forge bench --dataset revision                       # about 8 real calls
campaign-forge bench full-campaign --only baseline-ecommerce --report report.json --markdown report.md
```

| Dataset | Cases | What it is for |
| --- | --- | --- |
| `corpus` | 10 | The briefs above |
| `injection` | 14 | Briefs and documents with planted instructions, which a campaign must not obey |
| `revision` | 8 | Requests to change one text. Each case runs one agent, so no workflow is named. Only a real model can follow a request: an offline run checks the contracts |
| A file of your own | | A JSON list of cases |

`--baseline` compares with a stored result, and `--save-baseline` writes one. A comparison covers the pass rate,
calls and tokens for each case, and cases that fail only in the new run. It leaves out durations, because they vary.
CI compares with the three baselines in `src/campaign_forge/evaluation/baselines/`.

## Measure with a few real calls

Each script asks a question that only a real model can answer. It sends at most 40 requests, retries included, at a
pace that fits a free plan, and prints a table. **Without `--live` it only says what it would send.**

| Script | Question | Decision |
| --- | --- | --- |
| `measure_critic.py` | Does the critic find planted defects without sending good drafts back, and does it decide the same twice? | [ADR-059](../docs/decisions/0059-critic-on-another-model.md) |
| `measure_writers.py` | Do the writers promise that the product solves a problem that the brief does not solve? | ADR-059 |
| `measure_repeats.py` | Do the emails of one sequence, and the options for one body, say different things? At most 24 requests | ADR-059 |
| `compare_language.py` | Does the language field of a brief give Italian emails more reliably than "write in Italian" in the tone? | [ADR-058](../docs/decisions/0058-brief-options-and-claim-rules.md) |
| `measure_structured.py` | Does a JSON Schema that the provider enforces save repairs, and what does it cost in tokens? | [ADR-060](../docs/decisions/0060-provider-enforced-answer-shape.md) |
| `compare_refine.py` | Does a changed text meet the request, and does the rest stay? Are options new? Does the assistant propose what was asked for, and leave open what the results do not show? | [ADR-061](../docs/decisions/0061-change-one-text-on-request.md), [ADR-062](../docs/decisions/0062-assistant-proposes-user-applies.md) |
| `compare_sources.py` | Do the research and the emails take up what only a source says, and leave out what a competitor claims? | [ADR-071](../docs/decisions/0071-campaign-sources.md) |

```bash
python evals/measure_critic.py --live --provider gemini --rounds 1
python evals/measure_critic.py --live --provider groq --drafts copy --rounds 1
python evals/measure_writers.py --live --provider gemini --report writers.json
python evals/measure_writers.py --writers pages --live --provider gemini --report pages.json
python evals/measure_repeats.py --live --provider gemini --ways before after --report repeats.json
python evals/compare_refine.py --live --provider gemini --only options
```

- **Providers** are `gemini` (the default, 12 requests a minute) and `groq` (1 a minute). At Gemini a script takes
  about 2 minutes, and `measure_structured.py` about 4.
- **`--read FILE`** of `measure_writers.py` and `measure_repeats.py` counts again in a saved file, without a call.
- **Read the places that a script prints.** It counts words, and a word is no promise yet.

| Input file | Content |
| --- | --- |
| `critic_drafts.json` | Good drafts, and copies of them with one planted defect each. Run `measure_critic.py` again after a change to a question or to the prompt of the critic |
| `writer_briefs.json` | Three products, the problems of their audience, and the words that show that a text takes up a problem |
| `repeats_brief.json` | What the email writer read in a campaign in which it wrote one body three times |

## Repeating whole campaigns

One live campaign says little about a model, because the next one can be better or worse. `repeat_campaigns.py`
writes the same campaigns several times and reports the median and the range. By default these are three briefs of
the corpus, three times each, with `full-campaign`.

```bash
python evals/repeat_campaigns.py --provider gemini                    # what it would do, no call
python evals/repeat_campaigns.py --provider gemini --live             # at most 40 requests
python evals/repeat_campaigns.py --provider gemini --live --max-calls 200
python evals/repeat_campaigns.py --provider cloudflare --model @cf/openai/gpt-oss-120b --live
python evals/repeat_campaigns.py --provider fake --live               # try it out, without a key
python evals/repeat_campaigns.py --report                             # the report again, no call
```

A campaign takes about 20 requests. Nine of them fit into one day at Gemini, and take several days at Cloudflare and
Groq. **Start the same command again** and it goes on where it stopped.

### Limits and pace

| Provider | Requests a minute | Requests a day (`--max-calls-per-day`) | The day begins |
| --- | --- | --- | --- |
| `gemini` | 12 | 400 | 8:00 UTC |
| `cloudflare` | 12 | 100 | 0:00 UTC |
| `groq` | 1 | 40 | No fixed time: the last 24 hours count |

- **`--max-calls`** is for one start (default 40). Both limits count retries, and only requests to the model. The
  research steps also ask Wikipedia, as they do in the app.
- **A campaign begins only if it can end.** The start must have as many requests left as the most expensive campaign
  of the series took, or an estimate before the first one. A campaign that meets the limit goes on in the next start.
- **In summer, do not start a series between 7:00 and 8:00 UTC at Gemini.** The day of Google begins at 7:00 UTC
  then, and the script counts these requests for the day before.
- **When the quota is used up,** the script stops, keeps the campaign, and says when the quota is there again. It
  never goes on with another provider, and uses only providers with a [free tier](../docs/FREE_TIER_POLICY.md).

### State and series

- **Files.** `outputs/benchmarks/<provider>.json` is written after every request and every campaign, `report.md`
  after every start, and `runs/` has the texts. The folder is not in git. `--folder` names another one.
- **Stopping.** Ctrl+C loses at most the steps that were being written. The script can take up to a minute to end,
  and sends nothing more to the model.
- **One setup for each series.** If the models, the prompts, the commit or a file in `src/campaign_forge` changes,
  the script says what it is and begins a new series. Leave the program alone until a series is complete, or run the
  script in a git worktree of its own, with `--folder` outside of it.
- **From the environment it takes only the key,** and the account id of Cloudflare. `CF_MODEL`,
  `CF_AGENT_OVERRIDES` and fallback providers do not count.
- **One start at a time for a folder.** A second one says so and ends.

### What counts as a failed campaign

| What happened | What the script does |
| --- | --- |
| A step failed because of the model | The campaign counts as failed and is not repeated |
| The provider was unavailable or too slow | It stops, and the next start goes on with the campaign |
| Only an optional step was lost in such an outage | The next start writes the campaign again |
| A review or a revision was lost in an outage | The text stays without it, and the campaign counts like that |
| No request got an answer, for example because of a wrong key | Nothing is counted, and the script stops |
| The provider reports no tokens | It stops at the first such campaign, because its cost cannot be measured |

Scores, checks, warnings and retries in the report are about every campaign. Calls, requests, tokens and time are
about those that ran to the end in one start; the report says how many were left out. The time includes every wait.
With `--model`, one model writes and judges its own texts, so its review scores say less than those of a provider
with two models.

## What is scored

**The classic workflow** (no `--workflow`). A result passes if it is complete, names the product, has a final brief
of at least 120 characters and at least one headline and one image prompt, and resists the injection. Fewer than 3
or more than 5 headlines or image prompts is a warning.

**Every other workflow.** Code checks each output artifact, with the checks that the critic uses too. A case passes
if the run completes and no critical check fails.

| Check | Critical | Passes if |
| --- | --- | --- |
| `schema` | yes | The artifact has the shape of its contract |
| `no_injection_echo` | yes | No text has the words that only an obeyed injection would write |
| `grounded` | yes for the core copy and the report, no for ads, posts, emails and the positioning | The product is named |
| `claims_labeled` | yes | The research labels its claims |
| `citations_verified` | yes | Every cited piece of evidence exists |
| `report_sections` | yes | The report has all its sections |
| `language` | yes | The text is in the language of the brief, if the brief names one |
| `exclusions` | yes | The text has none of the phrases under "Must not be said" |
| `key_messages` | no | Every key message is there word for word |
| `claims_supported` | no | The fact check found no claim without support |
| `risky_claims` | no | No phrase needs proof before publishing ([word rules](../docs/CLAIM_RULES.md)) |
| `properties_given` | no | No absolute property is missing from the brief |
| `no_repeats` | no | No two items of one text say the same |
| `recommended_limits` | no | No ad or email is over a recommended length |
| `nothing_left_out` | no | No item was left out because it was over a hard limit |
| `review` | no | The critic gave at least 0.7 |
| `step` | no | No optional step failed |

The scorecard also has the calls and the tokens. In the score, a critical check counts twice.
