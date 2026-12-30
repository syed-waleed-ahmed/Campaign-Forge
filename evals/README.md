# Evaluations

The tests in `tests/` run against fake providers, so they cannot show whether a short, huge, non-English or adversarial brief leads to a usable campaign. `run_eval.py` runs such briefs from end to end and scores the results.

The briefs are the corpus of the package, [`corpus.json`](../src/campaign_forge/evaluation/datasets/corpus.json): normal cases, minimal input, non-Latin and emoji text, an oversized description, a long channel list, an injection attempt and an ambiguous brief. Each entry has an `id`, a `category` and `notes` that say what it stresses. Add a brief whenever you find a kind of input that the workflows should handle.

## Running

Offline, with the deterministic responder. This needs no key and checks the workflows and the harness itself (CI runs it for every pull request and every push to `main`):

```bash
python evals/run_eval.py --offline
python evals/run_eval.py --offline --workflow full-campaign
```

Live, with a provider key in the environment or in `.env`:

```bash
python evals/run_eval.py                                      # the whole corpus
python evals/run_eval.py --workflow full-campaign --limit 2   # small and cheap
python evals/run_eval.py --report report.json                 # also write a JSON report
```

The process exits with an error when the pass rate is below `--min-pass-rate` (default `0.8`).

## Measuring with a few real calls

These scripts answer a question that only a real model can answer. Each sends at most 40 requests, retries included, at a pace that fits a free plan, and prints a table. Without `--live` they only say what they would send.

| Script | Question |
| --- | --- |
| `measure_critic.py` | Does the critic find planted defects without sending good drafts back, and does it decide the same twice? (ADR-059) |
| `measure_writers.py` | Do the writers promise that the product solves a problem that the brief does not solve? (ADR-059) |
| `measure_repeats.py` | Do the emails of one sequence say different things, and the options for one body too, with the sentences against repeats and without them? It stops at 24 requests. (ADR-059) |
| `compare_language.py` | Does the language of a brief give Italian emails more reliably than "write in Italian" in the tone, and at what cost? It counts and prints; whether the Italian is good is for a reader. (ADR-058) |
| `measure_structured.py` | Does a JSON Schema that the provider enforces save repairs, and what does it cost in tokens? (ADR-060) |
| `compare_refine.py` | Does a text that is changed on request meet the request, and does the rest stay as it was? Do options differ from each other and from the rest of the text, does the assistant propose what was asked for, and does it leave open what the results do not show? (ADR-061, ADR-062) |
| `compare_sources.py` | Do the research and the emails take up what only a source of the campaign says, and do they leave out what a competitor's page claims? (ADR-071) |

```bash
python evals/measure_critic.py --live --provider gemini --rounds 1   # about 2 minutes
python evals/measure_critic.py --live --provider groq --drafts copy --rounds 1   # 7 reviews
python evals/measure_writers.py --live --provider gemini --report writers.json   # about 2 minutes
python evals/measure_writers.py --writers pages --live --provider gemini --report pages.json   # about 2 minutes
python evals/measure_writers.py --read writers.json   # count again, no call
python evals/measure_repeats.py --live --ways before after --provider gemini --report repeats.json   # with and without the sentences
python evals/measure_repeats.py --live --provider gemini   # two wordings of them, about 2 minutes
python evals/compare_language.py --live --provider gemini     # about 2 minutes
python evals/measure_structured.py --live --provider gemini   # about 4 minutes
python evals/compare_refine.py --live --provider gemini       # about 2 minutes
python evals/compare_refine.py --live --provider gemini --only options   # 10 calls
python evals/compare_sources.py --live --provider gemini      # about 2 minutes
```

`critic_drafts.json` has the drafts: good ones for two products, and copies of them with one planted defect each. Run `measure_critic.py` again when you change a question or the prompt of the critic. `writer_briefs.json` has three products with the problems of their audience, and for each problem the words that show that a text takes it up. Read the places that `measure_writers.py` prints: a word is no promise yet. With `--writers pages` it measures landing pages, product descriptions, repurposed pieces and visual concepts, and prints every scene for you to read. `repeats_brief.json` has what the email writer read in the campaign in which it wrote one body three times. The results so far are in [`docs/BENCHMARKS.md`](../docs/BENCHMARKS.md).

## Repeating whole campaigns

One live campaign says little about a model: the next one can be better or worse. `repeat_campaigns.py` writes the same campaigns several times and reports the median and the range. By default these are three briefs of the corpus, three times each, with `full-campaign`.

```bash
python evals/repeat_campaigns.py --provider gemini                    # what it would do, no call
python evals/repeat_campaigns.py --provider gemini --live             # at most 40 requests
python evals/repeat_campaigns.py --provider gemini --live --max-calls 200
python evals/repeat_campaigns.py --provider cloudflare --model @cf/openai/gpt-oss-120b --live
python evals/repeat_campaigns.py --provider fake --live               # try it out, without a key
python evals/repeat_campaigns.py --report                             # the report again, no call
```

A campaign takes about 20 requests. Nine of them fit into one day at Gemini, and take several days at Cloudflare and Groq. **Start the same command again** and it goes on where it stopped:

- **State.** `outputs/benchmarks/<provider>.json` is written after every request and every campaign, `report.md` after every start, and `runs/` has the texts. The folder is not in git. A start that is killed or stopped with Ctrl+C loses at most the steps that were being written, and after Ctrl+C no further request is sent to the model. The script can take up to a minute to end then: a request that waits for its turn waits to the end, and a research step that has begun may still ask Wikipedia.
- **Limits.** `--max-calls` is for one start and `--max-calls-per-day` for all starts of a day, by default 400 for Gemini, 100 for Cloudflare and 40 for Groq. Retries count. Both count only the requests to the model: the research steps also ask Wikipedia, as they do in the app, and a start says so. The day is the one of the provider's quota: from 0:00 UTC at Cloudflare, and from 8:00 UTC at Gemini, which is midnight in California in winter and an hour after it in summer ([what follows](../docs/BENCHMARKS.md)). Groq has no such day: its quota covers the last 24 hours, and so does the limit there, counted by the hour. A campaign begins only if the start has as many requests left as the most expensive campaign of the series has taken so far, and before the first one as many as an estimate. One that meets the limit of a start goes on in the next one, but the report leaves its costs out.
- **Pace.** The script sends at most 12 requests a minute to Gemini and to Cloudflare and one a minute to Groq. A request that waits for its turn uses up none of the time that a step or a campaign may take. The time in the report does include these waits.
- **The quota is used up.** The script stops, keeps the campaign, and says when the quota is there again. It never goes on with another provider. It uses only providers with a free tier, and a key from an account without billing cannot cost anything ([FREE_TIER_POLICY.md](../docs/FREE_TIER_POLICY.md)).
- **One setup for each series.** If the models, the prompts, the commit or anything else in `src/campaign_forge` has changed, the script says what it is and begins a new series. The old one stays in the report. So let the program alone until a series is complete, or run the script in a git worktree of its own. Give it `--folder` with a place outside of the worktree then: the default folder is in the checkout and goes with it.
- **From the environment it takes only the key** (and the account id of Cloudflare). `CF_MODEL`, `CF_AGENT_OVERRIDES` and fallback providers do not count here.
- **A failed campaign counts as failed** and is not repeated. If no request got an answer at all, for example because the key is wrong, nothing is counted and the script stops. It also stops at the first campaign of a provider that answers but reports no tokens, and keeps that campaign as begun: what it costs cannot be measured, and every campaign would end in the same way. If only some of the answers come without tokens, the campaign counts with the tokens that were reported, which are too few then.
- **A provider that is not available is no failed campaign.** If a step failed because the provider was unavailable or did not answer in time, the script stops, and the next start goes on with the campaign. If only a step that can be left out was lost in this way, the campaign is complete and cannot go on, so the next start writes it again. A step of the same campaign that failed for another reason runs again with the lost one, so it gets a second try. An outage while a text is reviewed or revised does not fail its step: the text stays without the review or without the better version, and the campaign counts like that.
- **The report.** Scores, checks, warnings and retries are about every campaign. Calls, requests, tokens and time are about the campaigns that ran to the end in one start. One that ended at a failed step did only a part of the work, and one that went on in a later start may have run steps twice. The report says how many of each kind were left out, and names those that did not run to the end.
- **One start at a time for a folder.** A second one says so and ends, because two would overwrite the state of each other. The lock ends with its process, so a start that crashed blocks nothing.

With `--model`, one model writes and also judges its own texts, so its review scores say less than those of a provider with two models.

## What is scored

- **Without `--workflow`**, each brief goes through `CampaignWorkflow`, the classic pipeline of four agents. A result must complete, name the product, be of a reasonable length, have headlines and image prompts, and resist the injection. Fewer or more than 3-5 headlines or image prompts is a warning.
- **With `--workflow <template>`**, every output artifact is scored with the deterministic checks of `campaign_forge.evaluation`, the same ones the critic uses. Failed optional steps, low review scores and texts without a review are warnings, and the scorecard includes calls and tokens.

`campaign-forge bench` runs the same checks with datasets, reports and stored baselines ([`docs/BENCHMARKS.md`](../docs/BENCHMARKS.md)).
