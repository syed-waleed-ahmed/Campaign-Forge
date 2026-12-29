# Evaluations

The tests in `tests/` run against fake providers, so they cannot show whether a short, huge, non-English or adversarial brief leads to a usable campaign. `run_eval.py` runs such briefs from end to end and scores the results.

The briefs are the corpus of the package, [`corpus.json`](../src/campaign_forge/evaluation/datasets/corpus.json): normal cases, minimal input, non-Latin and emoji text, an oversized description, a long channel list, an injection attempt and an ambiguous brief. Each entry has an `id`, a `category` and `notes` that say what it stresses. Add a brief whenever you find a kind of input that the workflows should handle.

## Running

Offline, with the deterministic responder. This needs no key and checks the workflows and the harness itself (CI runs it on every push):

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

These scripts answer a question that only a real model can answer. Each sends at most 40 requests, retries included, at a pace that fits a free plan, and prints a comparison. Without `--live` they only say what they would send.

| Script | Question |
| --- | --- |
| `compare_critics.py` | Does the critic with yes/no questions find planted defects at least as well as the one with scores from 1 to 5, without sending good drafts back? (ADR-059) |
| `compare_language.py` | Does the language of a brief give Italian emails more reliably than "write in Italian" in the tone, and at what cost? It counts and prints; whether the Italian is good is for a reader. (ADR-058) |
| `measure_structured.py` | Does a JSON Schema that the provider enforces save repairs, and what does it cost in tokens? (ADR-060) |

```bash
python evals/compare_critics.py --live --provider gemini      # about 4 minutes
python evals/compare_language.py --live --provider gemini     # about 2 minutes
python evals/measure_structured.py --live --provider gemini   # about 4 minutes
```

`critic_drafts.json` has the drafts: three good ones, and six copies with one planted defect each.

## What is scored

- **Without `--workflow`**, each brief goes through `CampaignWorkflow`, the four-agent pipeline of version 1. A result must complete, name the product, be of a reasonable length, have headlines and image prompts, and resist the injection. Fewer or more than 3-5 headlines or image prompts is a warning.
- **With `--workflow <template>`**, every output artifact is scored with the deterministic checks of `campaign_forge.evaluation`, the same ones the critic uses. Failed optional steps and low review scores are warnings, and the scorecard includes calls and tokens.

`campaign-forge bench` runs the same checks with datasets, reports and stored baselines ([`docs/BENCHMARKS.md`](../docs/BENCHMARKS.md)).
