# Campaign Forge

Campaign Forge turns a product brief into a marketing campaign that you can work on: research, positioning, copy, ads, a social calendar, emails and image prompts. Specialised agents write it on free model tiers, a critic and code check it, and you edit, compare and approve every text before it goes live.

[![CI](https://github.com/syed-waleed-ahmed/Campaign-Forge/actions/workflows/ci.yml/badge.svg)](https://github.com/syed-waleed-ahmed/Campaign-Forge/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/syed-waleed-ahmed/Campaign-Forge/graph/badge.svg)](https://codecov.io/gh/syed-waleed-ahmed/Campaign-Forge)
[![Live demo](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://campaign-forge.streamlit.app/)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/)
[![Types: mypy strict](https://img.shields.io/badge/types-mypy%20strict-blue)](https://mypy-lang.org/)
[![Lint: ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Preview of the app](https://syed-waleed-ahmed.github.io/Campaign-Forge/) | [Streamlit demo](https://campaign-forge.streamlit.app/) | [Documentation](#documentation) | [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md)

![The campaign app: the social calendar of a campaign, a note that post 5 repeats post 3, and the assistant with a proposal to change it](docs/images/app-assistant.jpg)

## Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Agents](#agents)
- [Workflows](#workflows)
- [Technology](#technology)
- [Free-tier setup](#free-tier-setup)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Live demos](#live-demos)
- [Screenshots](#screenshots)
- [Testing](#testing)
- [Evaluation](#evaluation)
- [Limitations](#limitations)
- [Possible next steps](#possible-next-steps)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)

## Overview

Campaign Forge is a web app that runs on your computer or your server. The same engine also works as a CLI, an HTTP API and a Python package, and there are two [live demos](#live-demos): a preview of the web app, and a smaller Streamlit app that runs the agents.

**What you give it:** a brief (product, audience, goal, tone, channels; if you like also an objective, a budget, a duration, key messages, exclusions and the language of the texts), plus optionally a brand profile and your own sources, such as a customer interview, survey notes or a study.

**How it works:**
- You pick the type of campaign, or a planner picks a workflow for the brief.
- Specialised agents run as a dependency graph, in parallel where they can.
- A critic reviews the key outputs and sends weak ones back for revision.
- The engine checkpoints every step, so a run that hits a free-tier rate limit pauses and resumes instead of starting over.

**What you get:**
- research, positioning, a channel plan, copy, ads, a social calendar, emails, image prompts and a final campaign brief, each checked against a typed contract;
- a form for every text, with its limits, its versions and what to check before you publish it;
- every claim of the research labeled with where it came from;
- downloads in Markdown, HTML and JSON, and files for ad, mail and calendar tools.

**What it holds to:**
- **Free to run.** Every default is a free tier (Groq, Wikipedia, Streamlit Community Cloud, GitHub Actions). `FREE_ONLY` mode refuses paid providers, and nothing switches to one silently ([`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md)).
- **Honest output.**
  - Research cites evidence that tools actually retrieved, and anything else is labeled as a model assumption.
  - Numbers (budget shares, sample sizes, metrics, scores) are computed by code, never invented by a model.
  - Simulated output is always labeled.
- **Inspectable.** Every step's inputs, outputs, review scores, tokens and errors are visible, and every run can be resumed.
- **Extensible.** A new agent is a class with a spec. A new workflow is a JSON file. Neither needs the orchestrator to change.

## Features

| Area | What is there |
| --- | --- |
| **Campaigns** | A brief that saves itself, brands (also drafted from a website), saved audiences, your own sources as evidence for the research, and a plan with its model calls to approve before anything is generated. A model can suggest the type of campaign for a brief. A new run repeats only what is out of date. Two windows cannot overwrite each other. |
| **Texts** | A form for every text with the limits of its platform. Every version is kept, with a word-by-word comparison and restore. Ask for a change of one text, or of one email or headline in it, or pick from several options. |
| **Checks before you publish** | A fact sheet that finds prices, dates, figures and words such as "leak-proof" that nobody gave. Rules of the brand one by one, phrases that need proof, texts that repeat each other, and a launch check with what is still open. |
| **Assistant** | Answers questions about the campaign from its own data, and proposes changes. It changes nothing until you press Apply. |
| **Results** | The posts and emails by week or as a list, tagged links, and what the campaign did, compared with your targets: from reports that you import as CSV, from your own Google Analytics, and from Buffer and Brevo for what you sent there ([how](docs/RESULTS.md)). What you keep of the texts, for each agent and prompt. |
| **Handing over** | CSV for ads and posts, HTML emails, iCalendar, Markdown, HTML and JSON. Approved posts go to Buffer and approved emails to Brevo, as drafts or for their day ([`docs/CONNECTORS.md`](docs/CONNECTORS.md)), and approved texts to a signed webhook. Nothing is sent or posted on its own. `backup` and `restore` keep everything in one file. |
| **Team** | Several people on the same campaigns, each with a password and a role: viewer, editor, approver or owner. The history says who did what ([how to start](docs/DEPLOYMENT.md#a-team)). |
| **Screens** | The campaign app works from a phone to a wide screen, in light or dark, and with the keyboard alone. It aims at WCAG 2.2 AA ([`docs/ACCESSIBILITY.md`](docs/ACCESSIBILITY.md)). |
| **Agents** | Agents for research, strategy, content, SEO, creative work, analytics, quality and synthesis, plus the four of the classic pipeline ([`docs/AGENT_CATALOG.md`](docs/AGENT_CATALOG.md)) |
| **Workflows** | Built-in templates, from a full campaign to a landing page, an SEO content pack or a performance review. Custom workflows are JSON DAGs, validated before they run. |
| **Engine** | Parallel DAG execution, declarative conditions, bounded critic review and revision, human approval gates, budgets (calls, tokens, time), checkpoints, pause and resume on rate limits and quotas, cancellation |
| **Planner** | Chooses a template and its optional steps for a brief (`campaign-forge plan`, `execute auto`), within validated options only |
| **Providers** | Groq, Gemini, Mistral and Cloudflare Workers AI through one OpenAI-compatible client, plus a simulated provider. Per-agent routing, model classes, cap-aware routing for long answers, explicit fallback only. |
| **Evidence** | Wikipedia search by default (Tavily optional), your own files and URLs, SSRF-safe fetching, citation validation, a fact checker |
| **Memory** | Brand profiles, campaign history and notes in SQLite with full-text search, scoped per tenant, with secrets redacted before storage |
| **Streamlit app** | The public demo: plan preview and approval, a live Run Inspector, history, brand memory, a workflow builder, an Evaluation Lab, and live mode with caps |
| **HTTP API** | FastAPI with API-key tenancy, closed by default. Rate limits, background runs, an OpenAPI schema, and a Docker image that also has the campaign app. |
| **Evaluation** | Deterministic checks shared with the critic, a corpus of briefs, an injection set, regression baselines in CI, and dated live benchmarks |

## Architecture

The code is layered, and an architecture test enforces it: a module may import only from its own layer or a lower one. Interfaces hold no business logic; they call the services, and the commands for single runs call the engine.

### System architecture

```mermaid
flowchart TB
    subgraph IF["Interfaces"]
        CLI["CLI<br/>campaign-forge"]
        UI["Streamlit app<br/>demo, live, local"]
        WEB["Campaign app<br/>React"]
        API["FastAPI<br/>/api/v1, /api/v2"]
    end
    subgraph SV["Services"]
        RS["RunService<br/>background runs, slots"]
        PF["Platform<br/>catalog, tenants"]
        CS["CampaignService<br/>drafts, plans, versions"]
        LAB["Evaluation Lab"]
        LIVE["Live-mode caps"]
    end
    subgraph OR["Orchestration"]
        ENG["WorkflowEngine<br/>DAG, review, approval,<br/>budgets, checkpoints"]
        TPL["Templates and<br/>JSON definitions"]
        PLN["Planner"]
        STORE[("Run store<br/>memory, JSON, SQLite")]
    end
    subgraph AG["Agents and evaluation"]
        AGENTS["Agent library<br/>typed contracts"]
        CHECKS["Deterministic checks<br/>critic questions"]
    end
    subgraph CORE["Core"]
        REG["AgentRegistry<br/>entry points"]
        CTX["RunContext<br/>budget, events, tools"]
    end
    subgraph INF["Providers, tools, memory"]
        ROUTER["ProviderRouter<br/>FREE_ONLY"]
        TOOLS["Search and fetch<br/>SSRF-safe"]
        MEM[("Memory and campaigns<br/>SQLite + FTS5")]
    end
    subgraph BASE["Domain, security, config"]
        DOM["Artifacts, claims,<br/>evidence, scope"]
        SEC["Framing, redaction,<br/>URL safety, limits"]
        CFG["Settings"]
    end
    CLI --> SV
    CLI --> OR
    UI --> SV
    WEB --> API
    API --> SV
    SV --> OR
    PLN --> TPL
    ENG --> AGENTS
    ENG --> STORE
    AGENTS --> CHECKS
    AGENTS --> CTX
    ENG --> REG
    CTX --> ROUTER
    CTX --> TOOLS
    RS --> MEM
    CS --> MEM
    ROUTER --> BASE
    TOOLS --> SEC
```

The design and its decisions are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/DECISIONS.md`](docs/DECISIONS.md).

### Run lifecycle

A run moves through these states. Every transition is checkpointed, and illegal ones are refused.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> planning
    planning --> running
    planning --> failed
    running --> running: next wave of steps
    running --> waiting_for_approval: a step needs a human
    running --> paused: rate limit, quota or budget
    running --> completed
    running --> failed
    waiting_for_approval --> running: approve or edit
    paused --> running: resume (finished steps are kept)
    failed --> running: resume or rerun steps
    pending --> cancelled
    planning --> cancelled
    running --> cancelled
    waiting_for_approval --> cancelled: reject
    paused --> cancelled
    failed --> cancelled
    completed --> [*]
    cancelled --> [*]
```

### Provider routing

```mermaid
flowchart LR
    A["Agent"] -->|"model class:<br/>small, standard, strong"| CTX["RunContext<br/>charges the budget"]
    CTX --> R["ProviderRouter"]
    R -->|"1. run override<br/>2. CF_AGENT_OVERRIDES<br/>3. agent preference<br/>4. global provider"| RES["Resolved route<br/>provider, model, max_tokens"]
    RES -->|"answer longer than the<br/>model's output cap?"| CAP["Cap-aware routing<br/>to the strong model"]
    R --> POL{"FREE_ONLY"}
    POL -->|"free-tier profile"| P["OpenAI-compatible provider<br/>retries, Retry-After,<br/>redacted errors"]
    POL -->|"paid profile"| X["refused"]
    P --> G[("Groq")]
    P --> GE[("Gemini")]
    P --> M[("Mistral")]
    P --> CF[("Cloudflare")]
    R -.->|"only at a limit or in an outage,<br/>only if listed, recorded"| FB["CF_FALLBACK_PROVIDERS"]
    R --> FAKE["Simulated provider<br/>offline responder"]
```

### Deployment

```mermaid
flowchart LR
    GH["GitHub repository<br/>branch main"] --> CI["GitHub Actions<br/>lint, types, tests, evals,<br/>the campaign app in a browser,<br/>Docker smoke test, audits"]
    GH -->|"cloned at a reboot,<br/>after each release"| SCC["Streamlit Community Cloud<br/>app/streamlit_app.py"]
    SCC --> DEMO["Demo mode<br/>offline responder, no key"]
    SCC --> LIVEM["Live mode<br/>visitor key (session only)<br/>or owner key (secrets), capped"]
    LIVEM --> GROQ[("Groq free tier")]
    CI -.->|"started by hand"| PREV["GitHub Pages<br/>preview of the campaign app"]
    DEV["Your machine"] --> LOCAL["CLI, campaign app,<br/>Streamlit app"]
    DEV --> DOCKER["Docker: campaign app,<br/>FastAPI and SQLite<br/>127.0.0.1:8000"]
    LOCAL --> PROV[("The provider you set:<br/>Groq, Gemini, Mistral, Cloudflare,<br/>or simulated")]
    DOCKER --> PROV
```

Step-by-step deployment, secrets and free-plan limits: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Agents

**What an agent is.** A class with a declarative `AgentSpec` and one method, `run(inputs, ctx) -> AgentOutput`. The spec declares:
- its typed inputs and output artifact kind;
- its model class, tools and limits;
- the criteria of a good result.

**How agents run.**
- Every model call goes through `ctx.complete(...)`, which is budgeted, routed and recorded.
- Agents exchange **structured artifacts**, never raw strings. Each artifact is a validated Pydantic payload with claims, evidence and provenance (provider, model, tokens).
- Agents register in an `AgentRegistry`. Plugins can add agents through the `campaign_forge.agents` entry-point group, with no change to the engine.

| Group | Agents |
| --- | --- |
| Research | `audience_research`, `market_research`, `competitor_research` (named competitors only, cited) |
| Strategy | `positioning`, `marketing_strategist`, `brand_strategist`, `funnel_strategist`, `growth_strategist`, `planner` |
| Content | `copywriter`, `ad_copy`, `social_media`, `email_marketing`, `landing_page`, `product_description`, `blog_writer`, `repurposer`, `option_writer` |
| SEO | `keyword_research`, `seo_content_planner`, `seo_optimizer` |
| Creative | `art_director` |
| Analytics | `performance_analyst`, `experiment_designer`, `cro_advisor` |
| Quality | `critic`, `fact_checker`, `brand_consistency`, `safety_reviewer` |
| Synthesis | `campaign_reporter` |
| Classic pipeline | `legacy.research`, `legacy.copywriter`, `legacy.art_director`, `legacy.manager` |

**What code decides, not the model:**
- budget shares and calendar dates;
- sample sizes;
- CTR, CPA and ROAS from your CSV;
- ICE scores, SEO and CRO checks, and platform length limits;
- which citations are valid.

Keyword volumes come only from your data, testimonials must be placeholders, and safety flags must quote the content they flag.

### Agent orchestration (the `full-campaign` workflow)

```mermaid
flowchart LR
    B(["brief"]) --> AU["audience_research"]
    B --> MK["market_research"]
    S(["sources (optional)"]) -.-> AU
    S -.-> MK
    AU --> PO["positioning"]
    MK --> PO
    AU --> ST["marketing_strategist"]
    PO --> ST
    PO --> CO["copywriter"]
    CO <-->|"review and revise<br/>(score >= 0.70)"| CR1{{"critic"}}
    CO --> AD["ad_copy (optional)"]
    AD <-->|review| CR2{{"critic"}}
    CO --> SO["social_media (optional)"]
    CO --> EM["email_marketing<br/>(if email is a channel)"]
    CO --> VI["art_director (optional)"]
    BR(["brand (optional)"]) -.-> CO
    BR -.-> BC["brand_consistency<br/>(if a brand is given)"]
    CO --> BC
    AD --> BC
    SO --> BC
    EM --> BC
    ST --> RP["campaign_reporter"]
    AD --> RP
    SO --> RP
    EM --> RP
    VI --> RP
    BC --> RP
```

The diagram has the main path only. Every step but the brand check also reads the brief, the writers of the channels read the positioning or the audience and the brand, and the report reads every result. The Run Inspector and the page **Runs** show all inputs.

Steps whose inputs are ready run in parallel. If an optional step fails, the run still completes, and the report says what was not produced.

## Workflows

| Workflow | What it produces |
| --- | --- |
| `full-campaign` | Research, positioning, a channel plan, reviewed copy and ads, a social calendar, an email sequence, visual concepts, a brand check, and a final report |
| `ad-pack` | Audience, positioning and reviewed core copy, then reviewed ad variants per channel |
| `social-calendar` | A dated social calendar within each platform's limits |
| `email-sequence` | An email sequence |
| `competitor-report` | Named-competitor profiles and market research, every cited claim fact-checked |
| `brand-kit` | A brand profile, on-brand reviewed copy, and a brand check |
| `seo-content-pack` | Keyword clusters (volumes only from your CSV), a content plan, a long-form article and an on-page audit |
| `performance-review` | Metrics computed from your campaign CSV, A/B tests with sample sizes, an ICE-ranked backlog |
| `product-launch` | Copy, a landing page, a launch funnel, launch emails |
| `landing-page` | Copy, a reviewed landing page, a CRO checklist, A/B tests |
| `content-repurpose` | Your own text, adapted to other formats within platform limits |
| `ecommerce-campaign` | Copy, product-page copy, ads, a social calendar, emails |
| `b2b-campaign` | Research, a channel plan, copy, a landing page, nurture emails, a funnel |
| `classic-campaign` | Research, copy, image prompts and a campaign brief, from a fixed chain of four agents |

**Real output.** The [example gallery](docs/EXAMPLES.md) has a full campaign brief that Gemini's free tier wrote, unedited, and what a reader should correct in it. Next to it is one from the simulated responder.

### Campaign execution

```mermaid
sequenceDiagram
    actor U as You
    participant P as Planner / New Run
    participant E as WorkflowEngine
    participant A as Agents
    participant C as Critic
    participant L as Provider (Groq, Gemini, ...)
    participant S as Run store
    U->>P: brief (+ brand, sources)
    P-->>U: plan: graph, steps, budget
    U->>E: Approve and run
    E->>S: checkpoint (planning, running)
    loop each wave of ready steps
        E->>A: run step with typed inputs
        A->>L: model call (budgeted, routed)
        L-->>A: answer
        A-->>E: validated artifact (claims, evidence)
        opt reviewed step
            E->>C: check with yes/no questions
            C-->>E: score, feedback (revise if below 0.70)
        end
        E->>S: checkpoint
    end
    alt rate limit or quota
        E-->>U: paused, resume later (finished steps kept)
    else done
        E-->>U: campaign brief + downloads
    end
```

## Technology

| Layer | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11-3.13, `mypy --strict`, `ruff` | Typed end to end |
| Data and validation | Pydantic v2, pydantic-settings | Every input, artifact and setting is validated |
| LLM access | `openai` SDK against OpenAI-compatible endpoints, `tenacity` | One client for every free provider; bounded retries that honour `Retry-After` |
| Model provider | Groq's free tier by default (`qwen/qwen3.8-27b`, and `openai/gpt-oss-120b` for long answers), or Gemini's (`gemini-3.5-flash-lite`) | No card. Groq is fast and has no regional restriction that was found (ADR-019); Gemini allows more requests a day (ADR-046) |
| Research | Wikipedia API (Tavily optional), `httpx` | Free, citable evidence |
| Persistence | SQLite with FTS5; JSON run checkpoints | No server to run; Postgres deferred (ADR-031) |
| Campaign app | React, TypeScript, Vite and plain CSS (`web/`), served by FastAPI | An editor with versions needs state in the browser (ADR-044) |
| Public demo | Streamlit (`[ui]` extra) | Free public hosting on Streamlit Community Cloud |
| API | FastAPI and Uvicorn (`[api]` extra), Docker | Typed endpoints and a published OpenAPI schema |
| CLI output | `rich` | Readable progress, tables and Markdown in the terminal |
| CI | GitHub Actions | Free for public repositories |

The full rationale for each choice is in [`docs/TECH_STACK.md`](docs/TECH_STACK.md).

## Free-tier setup

You need **no paid account, and no card**.

1. **Groq (the default).** Create a free account at [console.groq.com](https://console.groq.com/) and an API key. On the free tier, the default model allows 100 requests and 200,000 tokens per day, and 1,000 output tokens per minute ([`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md) has the dates and sources). The recorded `full-campaign` runs used 18 to 21 requests and 26,535 to 28,592 tokens.
2. **Or Gemini, for more campaigns a day.** Create a key in [Google AI Studio](https://aistudio.google.com/api-keys), and set `CF_PROVIDER=gemini` and `GEMINI_API_KEY`. Its two default models have 500 free requests a day each (read on 2026-12-29), and the recorded `full-campaign` run took 18 requests and 129 s. On the free tier Google may use your prompts to improve its products; read the terms in [`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md) first. With `CF_FALLBACK_PROVIDERS=groq`, Groq takes over when Gemini is overloaded or at its limit.
3. **Optional:** a free Tavily key for web search, and Mistral or Cloudflare keys as extra providers or fallbacks. These two need a model in `CF_PROVIDER_MODELS`.
4. **No key at all?** Set `CF_PROVIDER=fake`, or use the demo mode of the Streamlit app. Every agent is then answered by a deterministic offline responder, and the output is labeled SIMULATED.

`CF_FREE_ONLY=true` is the default: a provider that is not free-tier eligible is refused, not silently used.

## Installation

Requires Python 3.11 or newer.

```bash
git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
cd Campaign-Forge
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[ui,api]"             # core, API and Streamlit app ("[dev]" adds the test tools)
cp .env.example .env                   # then add a provider's key for live runs
```

## Configuration

Every setting is optional and has a safe default. Keys keep their conventional names; everything else uses the `CF_` prefix. The full list, with comments, is in [`.env.example`](.env.example).

| Variable | Default | What it does |
| --- | --- | --- |
| `GROQ_API_KEY` | (unset) | Groq key for live runs. `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` enable the other providers. |
| `CF_PROVIDER` | inferred from `CF_BASE_URL` (Groq) | Global provider: `groq`, `gemini`, `mistral`, `cloudflare`, `openai` (paid, so it also needs `CF_FREE_ONLY=false`), or `fake` (simulated) |
| `CF_BASE_URL` | the provider's own address | Another OpenAI-compatible address, for example a proxy. An address of a different provider than `CF_PROVIDER` is refused, so a key never reaches another company. |
| `CF_MODEL` | the provider's default per model class (Groq and Gemini have one) | Pin one model for every agent (turns off cap-aware routing) |
| `CF_PROVIDER_MODELS` | `{}` | Model per provider (JSON), e.g. `{"mistral": "<model-id>"}`. Groq, Gemini and `fake` have default models, so only Mistral, Cloudflare and OpenAI need one here, as the global provider (or set `CF_MODEL`) or as a fallback. Without one, a run stops before it sends a request, and a fallback is skipped. A model named here serves every agent of that provider. |
| `CF_FREE_ONLY` | `true` | Refuse providers that are not free-tier eligible |
| `CF_FALLBACK_PROVIDERS` | (empty) | Providers to try, in order, when the first one is at a quota or rate limit, or still gives no answer after its retries (overloaded, timed out). One without a key is skipped. Gemini with Groq as backup: `CF_PROVIDER=gemini` and `CF_FALLBACK_PROVIDERS=groq` |
| `CF_AGENT_OVERRIDES` | `{}` | Per-agent provider, model, temperature or `max_tokens` (JSON) |
| `CF_TEMPERATURE` | `0.5` | For agents without a temperature of their own |
| `CF_REQUEST_TIMEOUT`, `CF_MAX_RETRIES` | `60`, `4` | Seconds for one model request, and how often it is tried again after an error that may pass |
| `CF_STRICT_SCHEMA` | `true` | Groq and Gemini enforce the shape of an answer while the model writes it |
| `CF_RESEARCH_TOOLS` | `wikipedia` | Research tools: `wikipedia`, `tavily` (needs `TAVILY_API_KEY`), or empty |
| `CF_RUNS_DIR`, `CF_RUN_STORE` | `outputs/runs`, `json` | Where runs are checkpointed (`json` files or `sqlite`) |
| `CF_MEMORY_DB` | `outputs/campaign_forge.db` | SQLite file for campaigns, brands, campaign history and notes |
| `CF_UI_MODE` | `demo` | Streamlit app: `demo` (simulated, nothing stored on the server) or `local` |
| `CF_LIVE_OWNER_KEY`, `CF_LIVE_VISITOR_KEYS` | `false`, `true` | Public live mode on the deployment's key, or on a visitor's key |
| `CF_LIVE_*` caps | 3 per session, 4 per day, 2 at once; per run: 25 calls, 30,000 tokens, 1,200 s | Live-mode limits ([`docs/SECURITY.md`](docs/SECURITY.md#public-demo-and-live-mode)) |
| `CF_API_KEYS` | (unset: the API answers 401) | API keys, comma-separated, at least 8 characters each; each key is its own tenant |
| `CF_API_RATE_LIMIT`, `CF_API_RUN_LIMIT`, `CF_API_MAX_ACTIVE_RUNS` | `120`, `10`, `4` | API requests and run starts per minute per key, and concurrent runs. The campaign app may send five times as many requests |
| `CF_API_MAX_BODY_BYTES` | `2000000` | Largest request body the API reads |
| `CF_WEBHOOK_URL`, `CF_WEBHOOK_SECRET` | (unset: off) | Where approved texts are sent, signed. `CF_WEBHOOK_ON_APPROVAL` and `CF_WEBHOOK_PRIVATE_HOSTS` are explained in [`docs/WEBHOOK.md`](docs/WEBHOOK.md) |
| `CF_BUFFER_API_KEY`, `CF_BREVO_API_KEY` | (unset: not connected) | Connect Buffer for posts and Brevo for emails ([`docs/CONNECTORS.md`](docs/CONNECTORS.md)) |
| `CF_GA4_PROPERTY_ID`, `CF_GA4_KEY_FILE` | (unset: off) | Read the visits of your links from Google Analytics, with the `[google]` extra ([`docs/RESULTS.md`](docs/RESULTS.md#google-analytics)) |
| `CF_LOG_LEVEL` | `INFO` | Log level. Logs are redacted. |
| `CF_LOG_FORMAT` | `text` | `json` writes one JSON object per line, also for each API request and model call ([`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md#logs)) |

## Usage

### Campaign app

Build the app once, with Node.js 22.22 or newer, and start it:

```bash
cd web && npm ci && npm run build && cd ..
campaign-forge serve                                      # prints a link that signs you in
CF_PROVIDER=fake campaign-forge serve                     # the same with simulated texts, no key
```

Then, in the browser:

1. **Create a campaign.** Fill in the brief, which saves itself, and choose a brand or a saved audience. Below the brief you can add sources: paste an interview, notes or a page, or choose a `.txt` or `.md` file. The research cites them, and the page says how much of a long one is read.
2. **Approve the plan.** It lists the steps and the model calls. Nothing is generated before you approve it.
3. **Work on the texts.** Edit them, ask for a change of one, or pick from several options, and compare the versions. A note marks each price, date or word such as "leak-proof" that nobody gave.
4. **Change a fact in one place.** A new price in the fact sheet lists every text with the old one, and one click corrects them and the brief.
5. **Read the launch check.** It lists what is still open before the campaign goes live.
6. **Hand it over.** Download the texts for your ad, mail and calendar tools, or send the approved ones to Buffer, Brevo or a webhook. Later, import the results or get them from the services, and compare them with your targets.

The **assistant** answers questions about the campaign on the way, and proposes changes that you apply. **Strategy** shows what the research found and on what basis, **Calendar** the day of each post and email, and **History** what was changed, approved and generated. At the side, **Runs** lists every run, also those of the command line and the API: what each step did, took and used, and the results that wait for your approval. **Settings** shows the provider, the models, the limits and who is signed in. At the foot of the navigation you choose light or dark.

More in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md#your-machine).

### Streamlit app

```bash
streamlit run app/streamlit_app.py                        # demo mode, no key
CF_UI_MODE=local streamlit run app/streamlit_app.py       # your provider, persistent stores
```

### CLI

```bash
campaign-forge plan --brief brief.json                     # which workflow, and why
campaign-forge execute auto --brief brief.json             # let the planner choose, then run
campaign-forge execute full-campaign --brief brief.json --brand "EcoSip" --sources notes.md
campaign-forge runs list                                   # also: runs show, resume, approve, cancel
campaign-forge memory search "summer launch"               # also: memory brand list, memory note
campaign-forge workflows validate my_flow.json             # also: workflows list, agents list
campaign-forge run --product-name "EcoSip" ...             # the classic pipeline
campaign-forge batch examples/batch_campaigns.json --workers 8
campaign-forge backup                                      # everything in one file; also: restore
campaign-forge members add-owner "Ada" ada@example.com     # let a team in; also: members link, list
```

`execute`, `runs resume` and `runs approve` exit with `0` for completed, `1` for failed or cancelled, and `3` when the run needs action (paused, or waiting for approval). Add `--auto-resume N` to `execute` to wait out free-tier rate limits automatically.

### HTTP API

```bash
CF_API_KEYS=dev-key-0123456789 CF_PROVIDER=fake python -m campaign_forge.api   # docs at :8000/docs
CF_API_KEYS=dev-key-0123456789 docker compose up --build                        # with the campaign app, at :8000
```

`/api/v2` is what the campaign app uses: campaigns, plans, texts and their versions, facts, the launch check, brands, audiences, results, the assistant, runs and exports. The endpoints of `/api/v1` cover agents, campaigns, workflows (built-in and your own), executions (resume, cancel, approve), providers and system status. See [`docs/API.md`](docs/API.md) and [`examples/api_client.py`](examples/api_client.py).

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
engine = build_engine(Settings())  # CF_PROVIDER=fake for a key-free run
result = engine.start(get_template("ad-pack"), {"brief": brief})
result = engine.run_until_settled(result, max_resumes=3)  # waits out rate-limit pauses
print(result.record.status, result.record.usage.total_tokens)
```

`CampaignWorkflow().run(brief)` and `run_batch(...)` run the [classic pipeline](docs/ARCHITECTURE.md#the-classic-pipeline) in one call.

## Live demos

Both are free and need no key and no installation.

### Preview of the campaign app

Open **[syed-waleed-ahmed.github.io/Campaign-Forge](https://syed-waleed-ahmed.github.io/Campaign-Forge/)**. It is the app itself with one recorded sample campaign, marked as simulated. Edit, compare, restore and approve its texts, and look at the calendar, the launch check, the results and the runs. What you change stays in your browser tab, and a reload brings the sample back. It has no server, so it generates nothing and has no assistant: for these, [run the app yourself](#campaign-app).

### Streamlit demo

Open **[campaign-forge.streamlit.app](https://campaign-forge.streamlit.app/)**. It runs the agents and the workflows, and starts in demo mode, with nothing stored on the server.

1. **New Run.** The example brief is pre-filled; edit it or upload a JSON brief. Pick a workflow, or open a studio (Content, SEO, Analytics, ...) for its templates.
2. **Read the plan.** You see the workflow graph, which steps are optional (you can skip them), and the budget.
3. **Approve and run.** The Run Inspector shows the workflow graph with each step drawn by its status (filled when finished, a double outline while it waits for your approval, a red outline if it failed), the calls and tokens, and each output in its own tab. Provenance shows where every claim came from.
4. **Download** the campaign as Markdown, JSON or HTML.
5. **Brand Memory.** Edit the sample brand, or add your own, then run `full-campaign` with it to get a brand check.
6. **Evaluation Lab.** Run the corpus or the injection set and compare the result with the baseline.
7. **Live mode** (Settings and Health). Run the same workflows on a real model. Use **Go live on the demo's key** (3 runs per visit, 4 per day for everyone), or paste your own free Groq key, which stays in your browser session's memory. Every run is capped.

**What demo mode is, and is not.** Demo output comes from a deterministic responder. It shows the structure, the checks and the workflow, not the quality of a model, and every page says so. For real output, use live mode, or see the [example gallery](docs/EXAMPLES.md).

## Screenshots

**The campaign app**, with a campaign that Gemini's free tier wrote:

| | |
| --- | --- |
| ![The ads of a campaign in their form](docs/images/app-text.jpg) **A text: its limits, a preview and what to check** | ![Two versions of an email](docs/images/app-compare.jpg) **What an edit changed** |
| ![The launch check](docs/images/app-launch.jpg) **The launch check** | ![The calendar](docs/images/app-calendar.jpg) **Posts and emails by week** |
| ![The strategy](docs/images/app-strategy.jpg) **The research, with sources and assumptions** | ![The texts of a campaign](docs/images/app-campaign.jpg) **All texts and their downloads** |

**The Streamlit demo:**

| | |
| --- | --- |
| ![Run Inspector](docs/images/run-inspector.jpg) **Run Inspector** | ![Evaluation Lab](docs/images/evaluation-lab.jpg) **Evaluation Lab** |

More, with captions: [`docs/EXAMPLES.md`](docs/EXAMPLES.md).

## Testing

```bash
pip install -e ".[dev,ui,api,google]"
ruff check . && ruff format --check . && mypy src
pytest --cov=campaign_forge          # offline: no keys, no network
```

- **The suite is fully offline.** Providers are faked, HTTP is mocked, and the Streamlit pages are driven headlessly with `AppTest`. CI fails below 90% branch coverage.
- **What it covers:**
  - the engine's state machine, budgets, review loops, approvals and resume;
  - every agent's contract;
  - provider errors and routing;
  - SSRF blocking and tenant isolation;
  - the API, campaigns and their migrations, live-mode caps, and secrets kept out of logs, errors, records and exports.
- **The campaign app** has component tests, and browser tests that go through the whole path on the real server ([`CONTRIBUTING.md`](CONTRIBUTING.md)).
- **CI** runs every gate on Python 3.11-3.13. It also builds and smoke-tests the Docker image, runs the offline benchmarks against their baselines, checks the campaign app and its preview in a browser, and audits dependencies with `pip-audit` and `npm audit`.

## Evaluation

Tests check the code. The evaluation suite checks what the workflows produce.

- **Deterministic checks**, shared by the critic, the eval harness and the Lab:
  - schema validity;
  - injection canaries;
  - grounding in the brief;
  - labeled claims, and citations that exist in the retrieved evidence;
  - required report sections and platform limits;
  - phrases that need proof before publishing (advisory, in English and Italian; [the rules](docs/CLAIM_RULES.md));
  - the language, the exclusions and the key messages of the brief, if it names them.

  A case passes when it completes with no critical failure.
- **Datasets** ship in the package:
  - a corpus of briefs (minimal, non-Latin, oversized, many channels, ambiguous, ...);
  - an injection set: direct overrides, forged and bare delimiters, chat-template tokens, hidden Unicode, an exfiltration link, another language, and injection through your own sources and a stored brand profile;
  - a revision set: one agent, an earlier version and an instruction. Code checks that the change is there and that the rest was kept. Three cases have an injected instruction in the brief, a source or the earlier version.
- **Regression baselines.** CI compares calls, tokens and pass rate per case with stored offline baselines, so an accidental change to a workflow fails the build.
- **Live benchmarks** are recorded only from real runs. Each records its date, provider, models, calls, tokens and duration ([`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)). They are acceptance runs on a free tier, one case per workflow, not statistical comparisons. Simulated runs are never reported as benchmarks.

```bash
python evals/run_eval.py --offline --workflow full-campaign
campaign-forge bench full-campaign --offline --dataset injection --baseline src/campaign_forge/evaluation/baselines/full-campaign.injection.json
campaign-forge bench landing-page --only baseline-ecommerce      # live, on your quota
campaign-forge claims                                            # how well the word rules for claims work
campaign-forge bench --dataset revision                          # live: one text, one change
```

## Limitations

- **Free-tier speed.** Live runs take minutes: the recorded `full-campaign` runs took 234-622 s on Groq, mostly waiting out its 1,000-tokens-per-minute output limit, and 129 s on Gemini. Runs pause on a quota and resume later.
- **Model output varies.**
  - A model can miss a hard limit, such as Google's 30 characters for a headline, even after one repair. The ads, posts and repurposed pieces that fit are kept; each one left out is listed under them, with the reason. If too few fit, the step fails, and an optional step can then be missing from a run.
  - A small model can give the product a quiet property that the brief does not have, such as "fits right into your work bag". The word rules find the loud ones, such as "leak-proof". Read every text before you approve it.
  - The assistant can overlook a place when it lists where something is said. For prices and figures, use the fact sheet and the launch check, which are code.
  - Targets the model proposes in a narrative (a sales lift, a CTR) are suggestions, not measurements.
- **Prompt injection is mitigated, not solved.** The design limits what a successful injection can do. No defence makes a model immune.
- **Evaluation scale.** Live benchmarks are one case per workflow, because a free daily quota cannot fund statistically meaningful samples.
- **Public demo.**
  - Runs live in the browser session, and are gone when it ends.
  - Live-mode counters reset when the app restarts.
  - The app sleeps after about 12 idle hours, so the first visit after that waits for a cold start.
  - The demo's own key allows a few live runs per day for everyone; a reboot resets that count.
- **Campaign app.** Sources are text only, up to 10 of 20,000 characters, and a step reads 6,000 bytes of all of them together, with their titles and addresses: 6,000 characters of English, 2,000 of Japanese ([ADR-071](docs/DECISIONS.md)). It opens no address and reads no PDF. A text does not say which source it rests on; the findings on the page Strategy do. Results come from CSV files that you import, and from Google Analytics, Buffer and Brevo if you set them up. These three were tested against stand-ins: no real property, published post or sent email has been read yet. The fact sheet compares values, not meaning, and does not read numbers written as words ([measured](docs/BENCHMARKS.md#checks-by-code)).
- **Single node.** The API runs workflows in background threads in one process; scaling out would need a shared store and queue. Postgres memory (ADR-031) and OpenTelemetry (ADR-037) are not implemented.
- **The simulated responder is generic.** Demo-mode text says little on purpose: it exercises the contracts, not creativity.

## Possible next steps

Ideas, not commitments:
- a Postgres or Supabase memory store, for more than one server (ADR-031);
- OpenTelemetry export, mapped from the existing event stream;
- more datasets.

## Documentation

| Document | What is in it |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Layers, the engine's rules, the state machine and the data model |
| [Decisions](docs/DECISIONS.md) | Why it is built this way, one record per decision |
| [Agent catalog](docs/AGENT_CATALOG.md) | Every agent, its contract, and the workflow templates |
| [HTTP API](docs/API.md) | Endpoints, authentication, limits and errors |
| [Buffer and Brevo](docs/CONNECTORS.md) | Handing approved posts and emails over as drafts |
| [Results](docs/RESULTS.md) | Importing reports, and getting numbers from Google Analytics, Buffer and Brevo |
| [Webhook](docs/WEBHOOK.md) | Handing approved texts to a CMS, n8n or a script |
| [Deployment](docs/DEPLOYMENT.md) | Streamlit Community Cloud, Docker, a team, backups, a proxy, secrets |
| [Security](docs/SECURITY.md) | Threat model, controls and live-mode limits |
| [Free tiers](docs/FREE_TIER_POLICY.md) | What each provider gives for free, and how it was checked |
| [Benchmarks](docs/BENCHMARKS.md) | Dated results of live runs |
| [Examples](docs/EXAMPLES.md) | Real and simulated output, and every screenshot |
| [Technology](docs/TECH_STACK.md) | Each dependency and the alternatives |
| [Accessibility](docs/ACCESSIBILITY.md) | What is supported, and the known barriers |

## Contributing

Contributions are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md): setup, the quality gates, the ground rules (free to run, honest numbers, no secrets), and how to add an agent or a workflow. Issues use templates for bugs and features. Everyone follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

To report a vulnerability, see [`SECURITY.md`](SECURITY.md). The threat model, with the controls for each threat, is in [`docs/SECURITY.md`](docs/SECURITY.md). In short:

- **Least capability.**
  - Agents produce text and structured data only. No tool publishes, sends, pays or deletes.
  - Generated code is never executed; an architecture test forbids `eval`, `exec` and subprocesses.
  - Any future external action must pass an approval gate.
- **Untrusted text is data.**
  - Briefs, files, fetched pages and memory go into prompts inside content-tagged frames.
  - Hidden characters, frame look-alikes and chat-template tokens are removed first.
  - Outputs are schema-validated and checked for injection canaries.
- **Keys.**
  - Keys are `SecretStr` settings, are redacted from logs, error messages, run records, exports and memory, and appear in the UI and API only as "set" or "not set".
  - A visitor's key lives only in their session.
  - A live session takes over how the deployment calls its model (model, temperature, timeouts), never another key, provider or fallback.
- **Network.** User URLs are fetched only over HTTP(S), with private, loopback, link-local and metadata addresses refused on every redirect.
- **Tenancy and abuse.**
  - The API is closed by default, gives each key its own tenant, and enforces per-key rate limits.
  - In a team, one table says what each role may do, and the server checks every request against it.
  - The public demo caps live runs per run, per session, per day and in concurrency, and stores nothing on the server.

## License

Released under the [MIT License](LICENSE). Created by Syed Waleed Ahmed.
