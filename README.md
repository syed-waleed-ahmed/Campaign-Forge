# Campaign Forge

[![CI](https://github.com/syed-waleed-ahmed/Campaign-Forge/actions/workflows/ci.yml/badge.svg)](https://github.com/syed-waleed-ahmed/Campaign-Forge/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/syed-waleed-ahmed/Campaign-Forge/graph/badge.svg)](https://codecov.io/gh/syed-waleed-ahmed/Campaign-Forge)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/)
[![Types: mypy strict](https://img.shields.io/badge/types-mypy%20strict-blue)](https://mypy-lang.org/)
[![Lint: ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Campaign Forge turns a product brief into a marketing campaign: research, positioning, a channel plan,
copy, ads, a social calendar, emails and image prompts. Specialised agents write it with free model
tiers, a critic and code check it, and a person edits, compares and approves every text.

It is a web app, an HTTP API, a command line tool and a Python library over one workflow engine.

[Live preview](https://syed-waleed-ahmed.github.io/Campaign-Forge/) ·
[Example output](docs/EXAMPLES.md) ·
[Documentation](docs/README.md) ·
[Changelog](CHANGELOG.md)

![The campaign app: the social calendar of a campaign, a note that post 5 repeats post 3, and the assistant with a proposal to change it](docs/images/app-assistant.jpg)

## Contents

- [Why](#why)
- [How it works](#how-it-works)
- [Results](#results)
- [Features](#features)
- [Live preview](#live-preview)
- [Quickstart](#quickstart)
- [Documentation](#documentation)
- [Limitations](#limitations)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)

## Why

A language model writes a marketing text in seconds. The work comes after that: finding the price that
nobody gave, the claim without a source and the email that repeats the last one, and knowing which
version somebody approved. Campaign Forge does this part as well.

- **It says where a statement comes from.** Research cites evidence that a tool retrieved. Everything
  else is labeled as an assumption of the model.
- **Code computes the numbers.** Budget shares, dates, sample sizes, metrics and scores never come from a
  model.
- **A person decides.** Nothing is published, sent or changed on its own.
- **It is free to run.** Every default is a free tier without a card, and a paid provider is refused
  unless you allow it.

## How it works

You give a brief: product, audience, goal, tone and channels. A brand profile and your own sources, such
as a customer interview, are optional. You or a planner choose one of 14 workflows. This is the largest
one, `full-campaign`:

```mermaid
flowchart TB
    brief(["Brief<br/>optional: brand, sources"]) --> research["Audience and market research"]
    research --> positioning["Positioning"]
    positioning --> plan["Channel plan"]
    positioning --> copy["Core copy"]
    copy --> ads["Ads"]
    copy --> social["Social calendar"]
    copy --> email["Emails<br/>if email is a channel"]
    copy --> visuals["Image prompts"]
    critic{{"Critic: score below 0.70<br/>sends it back once"}}
    copy <--> critic
    ads <--> critic
    copy & ads & social & email --> brand["Brand check<br/>if a brand is given"]
    plan & visuals & brand --> report["Campaign report"]
    report --> person(["You edit, compare and approve"])
```

The diagram shows the main path. The report reads the result of every step.

1. **Plan.** A workflow is a graph of steps. The campaign app shows the steps and the number of model
   calls, and generates nothing before you approve them.
2. **Run.** Steps whose inputs are ready run in parallel, within limits for calls, tokens and time. Each
   result must fit a typed contract, or the model is asked again.
3. **Review.** A critic answers yes/no questions about the core copy and the ads, and code computes the
   score. With Groq and Gemini, the critic is another model than the writer.
4. **Checkpoint.** Every step is saved. A run that meets a rate limit or a quota pauses and resumes with
   its finished steps.
5. **Edit and approve.** Code notes what to check in each text. Every version is kept.

30 agents and the four of the older [classic pipeline](docs/AGENT_CATALOG.md) are registered. A new agent
is a class with a specification, a new workflow is a JSON file, and neither changes the engine.
[Architecture](docs/ARCHITECTURE.md) has the details.

## Results

Each figure comes from a dated run or a labelled set in this repository. [Benchmarks](docs/BENCHMARKS.md)
has the method, every run and what the figures do not show.

| Question | Measured with | Result |
| --- | --- | --- |
| Do full campaigns finish and pass their checks? | 3 briefs, 3 times each, on Gemini's free tier, 2026-12-30 | **9 of 9** passed every critical check. Median: 15 model calls, 19,641 tokens, 93.4 s |
| Does the critic find planted defects? | 9 drafts, 6 with a defect, 2 rounds, `gemini-3.1-flash-lite`, 2026-12-29 | **12 of 12** defects sent back, and 0 of 6 good drafts |
| Does the fact sheet find wrong figures? | 28 unseen texts with 15 wrong figures, by code, 2026-12-29 | **14 of 15** found, and no note on correct words |

These are small samples: three briefs and one pair of models for the campaigns, and drafts about one
product, in English, by the author of the critic's questions.

## Features

- **Campaigns.** Briefs that save themselves, brands, saved audiences and your own sources. A new run
  repeats only the steps that are out of date.
- **Texts.** A form for every text with the limits of its platform. You can ask for a change of one part,
  choose from several options, compare versions word by word and restore one.
- **Checks before you publish.** Prices, figures and properties that nobody gave, phrases that need proof
  ([claim rules](docs/CLAIM_RULES.md)), texts that repeat each other, rules of the brand, and a launch
  check.
- **Assistant.** It answers questions from the data of the campaign and proposes changes. You apply them.
- **Calendar and results.** Posts and emails by week, tagged links, and results from CSV files, Google
  Analytics, Buffer and Brevo ([how](docs/RESULTS.md)).
- **Handing over.** CSV, HTML, Markdown, JSON and iCalendar files. Approved texts can go to
  [Buffer, Brevo](docs/CONNECTORS.md) or a [signed webhook](docs/WEBHOOK.md) when a person sends them.
- **Team.** Members with a password and a role: viewer, editor, approver or owner.
- **Providers.** Groq, Gemini, Mistral and Cloudflare Workers AI, and a simulated provider that needs no
  key. A fallback answers only if you list it.
- **Evaluation.** Datasets with unusual briefs and 14 injection cases, regression baselines in CI, and
  live benchmarks.

## Live preview

The [live preview](https://syed-waleed-ahmed.github.io/Campaign-Forge/) needs no key and no installation.
It is the campaign app with one recorded sample campaign, marked as simulated. You can edit, compare,
restore and approve its texts, and look at the calendar, the launch check, the results and the runs. What
you type stays in your browser tab, and a reload brings the sample back. The preview has no server, so it
generates nothing and has no assistant.

## Quickstart

You need Python 3.11 or newer. The campaign app is built with Node.js 22.22 or newer.

```bash
git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
cd Campaign-Forge
python -m venv .venv
source .venv/bin/activate            # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[api]"
cp .env.example .env
```

Then choose who writes, in `.env`:

| Setting | Texts come from |
| --- | --- |
| `GROQ_API_KEY=...` | Groq, the default, with a free key from [console.groq.com](https://console.groq.com/) |
| `CF_PROVIDER=gemini` and `GEMINI_API_KEY=...` | Gemini, with a free key from [Google AI Studio](https://aistudio.google.com/api-keys) |
| `CF_PROVIDER=fake` | No model and no key. The texts are simulated and labeled as such |

The free tier of Gemini allows more requests a day, but Google may use the prompts to improve its
products. [Free tiers](docs/FREE_TIER_POLICY.md) has the limits and terms of each provider, and
[Configuration](docs/CONFIGURATION.md) every setting.

### Campaign app

```bash
cd web
npm ci
npm run build
cd ..
campaign-forge serve                 # prints a link that signs you in
```

1. Create a campaign and fill in the brief.
2. Approve the plan. Nothing is generated before that.
3. Edit the texts, and read the notes beside them.
4. Approve the texts, and read the launch check.
5. Download the texts, or send them on.

`campaign-forge serve` listens on your computer only. [Deployment](docs/DEPLOYMENT.md) covers Docker, a
team, backups and a public address.

### Command line

Save a brief as `brief.json`:

```json
{
  "product_name": "EcoSip Bottle",
  "product_description": "Insulated bottle that keeps drinks cold for 24 hours.",
  "target_audience": "eco-conscious young professionals",
  "goal": "drive summer sales",
  "tone": "fresh and practical",
  "channels": ["instagram", "email"]
}
```

```bash
campaign-forge plan --brief brief.json                      # which workflow, and why
campaign-forge execute full-campaign --brief brief.json     # or "auto": the planner chooses
campaign-forge runs list                                    # also: show, resume, approve, cancel
campaign-forge workflows list                               # also: show, validate
```

`execute` exits with `0` when the run completed, `1` when it failed or was cancelled, and `3` when it is
paused or waits for an approval. `--auto-resume N` waits out rate limits. `campaign-forge --help` lists
every command, among them `memory`, `bench`, `members`, `backup` and `restore`.

### HTTP API

```bash
CF_API_KEYS=dev-key-0123456789 python -m campaign_forge.api                # http://127.0.0.1:8000/docs
python examples/api_client.py http://127.0.0.1:8000 dev-key-0123456789     # in a second terminal
```

Without `CF_API_KEYS`, every request below `/api/` gets 401. `docker compose up --build` with the same
variable starts the API and the campaign app in one container. The endpoints are in
[HTTP API](docs/API.md).

### Python library

```python
from campaign_forge import CampaignBrief
from campaign_forge.config import Settings
from campaign_forge.orchestration import get_template
from campaign_forge.orchestration.factory import build_engine

brief = CampaignBrief(
    product_name="EcoSip Bottle",
    product_description="Insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="eco-conscious young professionals",
    goal="drive summer sales",
    tone="fresh and practical",
    channels=["instagram", "email"],
)
engine = build_engine(Settings())  # reads .env and the environment
result = engine.start(get_template("ad-pack"), {"brief": brief})
result = engine.run_until_settled(result, max_resumes=3)  # waits out rate limits
print(result.record.status, result.record.usage.total_tokens)
```

## Documentation

| Document | What it covers |
| --- | --- |
| [Configuration](docs/CONFIGURATION.md) | Every setting with its default |
| [Deployment](docs/DEPLOYMENT.md) | Your computer, Docker, a team, backups, a proxy, logs |
| [HTTP API](docs/API.md) | Endpoints, authentication, limits and errors |
| [Agent catalog](docs/AGENT_CATALOG.md) | Every agent, its contract, and the 14 workflows |
| [Architecture](docs/ARCHITECTURE.md) | Layers, the engine, the life of a run, the data model |
| [Decision records](docs/decisions/README.md) | Why it is built this way |
| [Security model](docs/SECURITY.md) | Threats, controls and what they leave open |
| [Benchmarks](docs/BENCHMARKS.md) | Every measurement with its date and limits |

The [index](docs/README.md) lists all pages, with those on results, connectors, claim rules, free tiers,
technology and accessibility.

## Limitations

- **Model output varies.** A model can miss a limit, or give the product a property that the brief does
  not have. Code finds many of these places, not all. Read every text before you approve it.
- **Free tiers are slow and small.** The recorded full campaigns took 234 to 622 s on Groq, mostly
  waiting for its limit on output tokens. Groq's limit of 100 requests a day for each model is enough for
  a few campaigns.
- **The fact sheet compares values, not meaning.** It does not read numbers written as words.
- **Prompt injection is mitigated, not solved.** The design limits what a successful injection can do.
- **Sources are short texts.** All sources of a campaign share 6,000 bytes of a request. The app reads no
  PDF and opens no address for a source.
- **Results from services are tested against stand-ins only.** No real Google Analytics property,
  published post or sent email has been read yet.
- **One process.** Runs execute in background threads of the server, and storage is SQLite or files.
  Scaling out would need a shared store and a queue.

## Contributing

Bug reports, documentation fixes, new agents and workflows, and evaluation briefs are welcome.
[CONTRIBUTING.md](CONTRIBUTING.md) explains the setup, the checks and the pull request process. Everyone
who takes part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Security

Please report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md), and not in a public
issue. The [security model](docs/SECURITY.md) lists the threats and the controls.

## License

Released under the [MIT License](LICENSE). Created by Syed Waleed Ahmed.
