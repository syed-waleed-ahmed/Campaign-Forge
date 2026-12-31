# Architecture

How Campaign Forge is built: its layers, the data that moves between them, and the rules the workflow engine keeps. The reasons behind each choice are in [DECISIONS.md](DECISIONS.md).

- [Goals and non-goals](#goals-and-non-goals)
- [System context](#system-context)
- [Layers](#layers)
- [Core concepts](#core-concepts)
- [Orchestration engine](#orchestration-engine)
- [Run lifecycle](#run-lifecycle)
- [Providers](#providers)
- [Evidence-backed research](#evidence-backed-research)
- [Memory and persistence](#memory-and-persistence)
- [Interfaces](#interfaces)
- [The classic pipeline](#the-classic-pipeline)
- [Security](#security)
- [Observability](#observability)
- [Testing and evaluation](#testing-and-evaluation)
- [Deployment](#deployment)
- [Known risks](#known-risks)

## Goals and non-goals

**Goals**

- One engine runs **declarative workflows** over a **registry of specialised agents**. A campaign, an SEO content pack or a performance review is data, not new orchestrator code.
- Every boundary is typed: inputs, model output, artifacts and settings are validated with Pydantic.
- Everything runs on free tiers ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)), with a deterministic, clearly labeled demo mode when no provider is available.
- Provenance is explicit. Every factual claim says whether it comes from the user, from evidence a tool retrieved, from stored memory, from the model's own knowledge, or from a calculation.
- Every run is bounded: model calls, tokens, time, revisions and repairs have hard limits.
- The core is a library with few dependencies. The Streamlit app and the API, which also serves the campaign app, are optional extras.

**Non-goals**

- **No acting in the world.** The system does not post to social networks, send email, manage ad accounts or spend money. Its outputs are exports and, if the owner of the server set them up, a signed webhook, Buffer and Brevo, to which a person sends approved texts. In Buffer and Brevo they are drafts; a person can also schedule a post in Buffer for its day ([ADR-070](DECISIONS.md)). Any future action of this kind needs an explicit human approval gate ([SECURITY.md](SECURITY.md)).
- **No paid data.** There are no search-volume, traffic or competitor-metric APIs. Such numbers come only from data the user supplies, or from the user's own accounts at Google Analytics, Buffer and Brevo.
- **No image generation.** The system writes prompts for image generators.
- **No distributed execution.** The engine runs in one process.
- **No open-ended loops.** The planner chooses among validated workflow options; it cannot start unbounded conversations between agents (ADR-002).

## System context

```mermaid
flowchart LR
    Visitor["Visitor"] --> UI["Streamlit app"]
    Marketer["Marketer"] --> WEB["Campaign app<br/>(React)"]
    WEB --> API
    Dev["Developer or host system"] --> LIB["Python library"]
    Dev --> CLI["CLI"]
    Integrator["Integrator"] --> API["FastAPI service"]

    UI --> CORE
    LIB --> CORE
    CLI --> CORE
    API --> CORE

    subgraph CORE["campaign_forge"]
        ENG["Workflow engine"]
    end

    CORE -->|HTTPS, OpenAI-compatible| LLM[("Free-tier providers<br/>Groq, Gemini, Mistral, Cloudflare")]
    CORE -->|bounded, permissioned| SRC[("Research sources<br/>user files, URLs, Wikipedia, Tavily")]
    CORE --> STORE[("Storage<br/>memory, JSON files, SQLite")]
    CORE --> EXP["Exports<br/>Markdown, JSON, HTML,<br/>CSV, iCalendar, ZIP"]
    CORE -->|"signed, approved texts only,<br/>if set up"| HOOK["Webhook receiver"]
    CORE -->|"approved posts and emails as drafts,<br/>later asks how they did,<br/>if set up"| SERVICES["Buffer, Brevo"]
    CORE -->|"reads visits of tagged links,<br/>if set up"| GA["Google Analytics"]
```

| Entry point | Audience | Hosting |
| --- | --- | --- |
| Python library | Developers who embed the engine | Anywhere |
| CLI (`campaign-forge`) | Developers, automation, CI | Local |
| Streamlit app | Public demo, end users | Streamlit Community Cloud, or local |
| Campaign app (`campaign-forge serve`) | Marketers who work on campaigns over time | Local, or any server that runs the API |
| FastAPI service | Integrators, and the campaign app | Local or Docker |

None of them contains business logic. The Streamlit app calls the core in-process, not through the API (ADR-006): free hosts run a single process, and an HTTP hop there would add a second moving part without benefit. The campaign app is a browser app, so it uses the API like any other client (ADR-044).

## Layers

Imports point downward only: a module may import from its own layer or a lower one. `tests/security/test_architecture.py` reads every import with the standard library's `ast` and fails on a violation. It also fails on `eval`, `exec`, `subprocess`, `pickle` and similar calls anywhere in the package.

| Layer | Modules in `campaign_forge` | Contents |
| --- | --- | --- |
| 6 Interfaces | `cli*`, `ui`, `api` | Command line, Streamlit app, HTTP service. The campaign app is in `web/`, outside the package; its build goes to `web_dist`. |
| 5 Orchestration and services | `orchestration`, `services`, `workflow`, `exports` | Engine, templates, planner, run stores; campaigns, sessions, background runs, catalog, live-mode limits, Evaluation Lab; the facade of the classic pipeline; Markdown, JSON and HTML renderers |
| 4 Agents and evaluation | `agents`, `evaluation` | The agent library and its output contracts; deterministic checks, datasets, the offline responder |
| 3 Core | `core` | `AgentSpec`, `AgentRegistry`, `RunContext`, `Budget`, events |
| 2 Capabilities | `providers`, `tools`, `memory`, `storage`, `llm` | Model providers and routing; search and fetching; the webhook, Buffer, Brevo and Google Analytics; SQLite memory; campaigns, content versions, custom workflows and their migrations |
| 1 Configuration | `config`, `loaders` | Settings, reading of user files |
| 0 Domain and security | `domain`, `models`, `security`, `parsing`, `exceptions`, `logging_config` | Artifacts, claims, evidence, scope; framing, redaction, URL safety; the exception hierarchy |

Inside `agents`, `library` holds one module per subject (research, strategy, content, web content, options, SEO, creative, analytics, critic, quality, safety, reporting, brand), and `schemas` holds the output contracts.

## Core concepts

**Brief.** `CampaignBrief` is the input every workflow starts from. It is frozen, forbids unknown fields and bounds the length of each field, so an extreme brief cannot inflate a prompt. A brand profile and the user's own sources are separate, optional inputs.

Six more fields are optional (ADR-058): objective, budget, duration, key messages, exclusions and the language of the texts. Every agent declares the ones it reads, like the other fields, in `InputSpec.fields`; `agents/brief_rules.py` turns them into rules, and `domain/brief.py` holds their meaning. A field that is not set leaves no trace in a prompt. If the brief names a language, the texts, the keywords and the SEO plan carry its tag in `language`.

**Artifact.** Artifacts are the only thing agents exchange (ADR-004):

| Field | Meaning |
| --- | --- |
| `id` | Unique id |
| `kind` | Namespaced, versioned type, e.g. `research.audience@1`. Each kind maps to one Pydantic model. |
| `data` | The validated payload as JSON data. `Artifact.from_model()` and `as_model()` convert to and from the model, so artifacts go into checkpoints and API responses without a registry lookup. |
| `claims` | `Claim(statement, basis, evidence_ids)` |
| `evidence` | The evidence those claims cite, so the artifact can be verified on its own |
| `produced_by` | Agent id and version, prompt version, provider, model, and the provider it fell back from |
| `usage` | Prompt and completion tokens |
| `language` | The language of the texts, if the brief names one |
| `created_at` | UTC timestamp |

**Provenance.** The basis of a claim is `user_provided`, `external_source`, `stored_memory`, `model_assumption` or `derived`. Only tools create `Evidence` records (source, title, excerpt, retrieval time, content hash); models never do. A claim with basis `external_source` must cite evidence ids that exist in the run, so a citation the model invents fails validation instead of reaching the user.

**AgentSpec.** Each agent declares its contract as data:

| Field | Purpose |
| --- | --- |
| `id`, `name`, `description`, `version`, `category`, `capabilities` | Identity and catalog metadata |
| `inputs`, `output_kind` | Named required and optional artifact kinds, and the kind it returns. `fields` of an input names the parts that the agent reads: it gets no others (ADR-051). |
| `prompt_version` | Recorded with every artifact |
| `allowed_tools` | Tool allowlist; the run context refuses any other tool |
| `model_class`, `provider` | `small`, `standard` or `strong`, and an optional preferred provider |
| `limits` | `max_tokens`, `max_calls`, `timeout_s`, `max_repairs` |
| `rubric` | The criteria of a good result, for the catalog. The critic asks its own questions (ADR-059) |

Agents are stateless: `run(inputs, ctx) -> AgentOutput`, and all state lives in the run. New agents register with the `AgentRegistry`, directly or through the `campaign_forge.agents` entry-point group, so another package can add agents without touching the engine.

**WorkflowDefinition.** A versioned DAG that serialises to JSON. A step names its agent, binds its inputs to upstream artifacts, and may have:
- a `when` condition (a declarative predicate, never evaluated code);
- a `review` block (critic, threshold, `max_revisions`);
- an `approval` flag;
- retries and a timeout.

`after` only orders steps: a step waits until the named steps finish, whatever their outcome. An input binding is a data dependency: if a required input's source did not succeed, the step is skipped; an optional input is left out. Built-in templates are written in Python, and user workflows are JSON (ADR-015).

**Campaign.** A campaign lasts longer than a run (ADR-041). It has a name, a type (a built-in template), a brief that may still have gaps, and a revision that every change raises. Its runs are ordinary runs. Each deliverable of a run becomes a content item, and every text of an item is a version: generated, edited, restored, copied from another campaign, corrected after a fact changed, changed on request or picked from options. Versions are only ever added. A version keeps a digest of the brief and the brand it was written from, so the app can mark a text as outdated when something that it depends on has changed (ADR-055).

**A change on request.** The agent that wrote a text can change it, or one part of it, as a person asks (ADR-061). That is a run of one step with the text and the instruction as inputs. For one part, the model returns only that part and code puts it in its place. The next generation reads the changed text, as it reads one that was edited by hand, and takes no step over from the run that changed it.

**The assistant.** It answers questions about one campaign and proposes changes to it (ADR-062). `services/assistant_context.py` chooses what the model reads, within a fixed number of tokens. `services/assistant.py` checks what it proposes, once when the answer arrives and again when the user applies it, and then calls the services that a click by hand calls. Its answers are runs of an engine of its own, which keeps them in memory, so they are not among the runs of the campaign.

```mermaid
flowchart LR
    B["Brief<br/>draft, saved with a revision"] --> P["Plan<br/>dry run on the offline responder"]
    P -->|"a person approves<br/>this revision"| R["Run<br/>engine and checkpoints"]
    R -->|"outputs, taken over once"| V["Content item<br/>version 1, 2, 3 ..."]
    V -->|"edit or restore,<br/>based on the newest version"| V
    V --> X["Export<br/>newest versions"]
```

**Facts and approval.** A campaign has a fact sheet that only a person writes (ADR-048). Code compares it, together with the figures in the brief and the campaign dates, with the texts:

| Part | What it does |
| --- | --- |
| `evaluation/figures.py` | Finds prices, percentages, ratings, dates and large counts in a text, and reads them as values |
| `evaluation/facts.py` | Says which of them nothing backs, and which are an older value of a fact |
| `evaluation/rewrite.py` | Writes a new value in the notation of the text |
| `evaluation/placeholders.py` | Finds gaps such as `[City]`, `{first_name}` or "TBD" |
| `evaluation/properties.py` | Finds absolute properties such as "leak-proof", from a list of English words (ADR-059) |
| `agents/repeats.py` | Finds items of one text that say the same, such as two emails with one body, by their common words (ADR-059). The contract of a writer uses it too. |
| `evaluation/launch.py` | The launch check: nine rules over all texts of a campaign, and one more for its brand |

Each finding is a `TextNote`: a field, the exact words, and what to check. Notes are computed when a text is read, so none is ever out of date. `ReviewService` reads what a person decided: which version is approved, and which figures, properties and fields are marked as right. `FactService` and `LaunchService` change it. The activity log is written in the same transaction as the change that it describes (ADR-049).

**Results.** A campaign can have imported performance files (ADR-056). Their rows are stored as they were read, one for each day, channel and text. Everything else is computed when it is asked for: which import counts for a day and channel, sums, rates, targets and comparisons. A missing number stays missing. Links, the calendar and the files for other tools are made from the newest versions in the same way and are not stored (ADR-057).

A server can also be allowed to ask a service for results (ADR-074). `services/results_sources.py` has the steps that all of them share: ask, count the requests, show, hold the answer, and save it when a person accepts it. A service is a class behind the protocol `ResultSource`.

- **Google Analytics** is `services/results_ga4.py`, on top of `tools/google_analytics.py` for the report and `tools/google_account.py` for the sign-in. What a website counted has a table of its own and is never added to what the channels report.
- **Buffer and Brevo** give the total of each post or email that the campaign sent there (ADR-075). `services/results_posts.py` finds these in the list of deliveries, and `results_buffer.py` and `results_brevo.py` ask for them with the clients that also send. Their rows are beside those of the files, but the newest total of a text in a channel counts, whatever its day. A file and a service never replace each other, and `services/results_overlaps.py` finds where both have numbers.

**Learning from edits.** `LearningService` compares each text that an agent wrote with the version that a person approved (ADR-067). It follows the versions from one to the other, so corrections from the fact sheet and restored versions do not count as rewriting. `services/kept.py` counts words, and `services/phrases.py` finds words that a person keeps removing from the texts of a brand. `BrandService.ban_term` is the only way from there into a brand. Results are computed when they are asked for. Only the answers to suggestions are stored, as hashes.

## Orchestration engine

```mermaid
flowchart TB
    S([Start or resume]) --> V{"Definition valid?<br/>agents enabled, no cycles,<br/>inputs satisfiable"}
    V -- no --> F(["Refused with the problems:<br/>no run is created or changed"])
    V -- yes --> R["Ready steps: dependencies done<br/>and condition true"]
    R --> D["Dispatch up to max_parallel<br/>(thread pool)"]
    D --> X["Agent runs: provider calls<br/>through budget and router"]
    X --> O{"Output meets its contract?"}
    O -- "no, repairs left" --> X
    O -- no --> SF["Step fails, dependants skipped,<br/>other branches continue"]
    O -- yes --> RV{"Review block?"}
    RV -- yes --> C["Critic answers yes/no questions,<br/>code computes the score"]
    C --> T{"Score high enough,<br/>or revisions used up?"}
    T -- no --> X
    T -- yes --> AP
    RV -- no --> AP{"Approval required?"}
    AP -- yes --> W([WAITING_FOR_APPROVAL])
    AP -- no --> CK["Checkpoint"]
    SF --> CK
    CK --> M{"More steps?"}
    M -- yes --> R
    M -- no --> E([COMPLETED or FAILED,<br/>finished artifacts kept])
```

The engine keeps these rules:

1. **Ready-set scheduling.** A step runs when every step it depends on has finished. Independent ready steps run in parallel, up to `max_parallel`.
2. **Failure isolation.** A failed step skips only the steps that need its output. The run keeps the finished artifacts as partial results, and fails only if a required step failed.
3. **Bounded loops.** A thread-safe `Budget` counts calls, tokens, tool calls, time, revisions and repairs. `llm_calls` counts every admitted call, including one the provider then refuses.
4. **Review.** A revision gets the critic's notes and, as `previous_draft`, the version they are about. The version with the best score is kept, so a revision never makes a step worse. If that score is still below the threshold after `max_revisions`, the step is accepted with a note, and keeps its score. If the critic gives no usable answer, the step keeps the text without a score and says that it was not reviewed (ADR-059).
5. **Pause, do not lose.** A quota error, a rate limit that outlasts its retries, an exhausted budget, or a person who asks for it pauses the run. The affected step returns to pending, finished steps stay done, and the record holds a `resume_after` hint. A resume gets a fresh budget.
6. **Approval gates.** A step marked `approval` waits for a person, who can approve or edit its output, or reject it, which cancels the run. Other branches carry on meanwhile.
7. **Cooperative cancellation.** A token is checked before each step and each provider call. Requests in flight are bounded by the request timeout. A step that exceeds its own timeout is abandoned: its token is set, and its thread ends at its next model call.
8. **Idempotent resume.** A step's result is keyed by a fingerprint of the agent, its critic and what its inputs say. A resume reuses matching results and runs only what changed, failed or never ran.
9. **Reuse.** A new run can take over finished steps of earlier runs (`Reuse`): those with the same fingerprint, the same models and the same research tools, as long as nothing before them runs again. This is decided before the first step, so it can be shown and counted before anyone approves the run. The record marks each such step with the run that made it (`reused_from`). It can also be asked for one step only, with what that step needs. Runs start from nothing unless a caller asks for reuse; campaigns do (ADR-051).

Only the main loop changes the run record. Worker threads run agents and return results. See ADR-022.

Default limits of a workflow definition; a template can set others, and the public demo caps them further ([SECURITY.md](SECURITY.md)):

| Limit | Default |
| --- | --- |
| Model calls per run | 40 |
| Tokens per run | 60,000 |
| Time per run | 600 s |
| Tool calls per run | 20 |
| Parallel steps | 3 |
| Review threshold | 0.70 |
| Revisions per reviewed step | 1 |
| Repairs per structured answer | 1 |

**Planning.** `campaign-forge plan` and `execute auto` choose the workflow for a brief. The rule-based planner is deterministic and works offline. The model planner may only choose a template that it was offered, which is every registered one that a brief alone can start, and leave out the optional steps that it was offered, which are those without a condition; the proposal is validated, and a rejected one falls back to the rules. In the campaign app the same agent suggests a type on request. There a rejected proposal is no suggestion, and a person decides (ADR-072).

## Run lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> PLANNING
    PLANNING --> RUNNING: definition valid
    RUNNING --> RUNNING: resumed after a crash
    RUNNING --> WAITING_FOR_APPROVAL: approval gate
    WAITING_FOR_APPROVAL --> RUNNING: approved or edited
    RUNNING --> PAUSED: quota, rate limit, budget or a person
    PAUSED --> RUNNING: resume
    RUNNING --> COMPLETED: all required steps succeeded
    RUNNING --> FAILED: a required step failed
    FAILED --> RUNNING: resume or rerun
    PENDING --> CANCELLED
    PLANNING --> CANCELLED
    RUNNING --> CANCELLED
    WAITING_FOR_APPROVAL --> CANCELLED: rejected
    PAUSED --> CANCELLED
    FAILED --> CANCELLED
    COMPLETED --> [*]
    CANCELLED --> [*]
```

`orchestration/state.py` holds the transitions as a table, and an illegal one raises `RunStateError`. A step is `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `SKIPPED`, `WAITING_FOR_APPROVAL` or `CANCELLED`.

A run record holds the run id, its scope, the workflow definition, the status, the state of each step, the artifacts, the last events, errors, usage against limits, and timestamps. It is everything needed to inspect, resume, approve or cancel the run, and it goes to the configured `RunStore`: in memory, JSON files or SQLite.

## Providers

```mermaid
flowchart LR
    A["Agent"] --> CTX["RunContext.complete"]
    CTX --> RT["ProviderRouter<br/>run override, CF_AGENT_OVERRIDES,<br/>agent preference, global provider"]
    RT --> G{"FREE_ONLY"}
    G --> OC["OpenAICompatibleProvider"]
    G --> FK["FakeProvider<br/>(tests, demo mode)"]
    OC --> PF["Profiles<br/>groq, gemini, mistral, cloudflare,<br/>openai (paid, refused by default)"]
    PF --> NET[("HTTPS")]
```

- **One protocol, one implementation, many profiles** (ADR-003). A profile holds a vendor's base URL, the name of its key variable, its models per class, its JSON-mode support, its output caps, the tokens that a model may spend on reasoning on top of its answer, and its free-tier eligibility.
- **Normalised errors.**
  - `RateLimitedError`, `ProviderTimeoutError` and `ProviderUnavailableError` are retried a bounded number of times, with exponential backoff that honours `Retry-After`. If that does not help, a fallback that is listed in `CF_FALLBACK_PROVIDERS` answers (ADR-047).
  - `QuotaExhaustedError` (a daily or monthly limit) is not retried. A listed fallback answers, or the run pauses.
  - `ProviderAuthError` and `ProviderBadRequestError` fail at once.
  - `TruncatedResponseError` (cut off at the token limit) and `InvalidJsonError` (kept back by the provider) are asked for once more, in fewer words and with more room. If that fails too, and after `EmptyResponseError` and `ContentFilteredError`, the step fails with a message that says what to change. A cut-off answer is never saved as if it were complete.
- **Structured output.** The router asks for JSON, validates it against the contract, and sends a bounded number of repair requests that name every problem. Groq and Gemini also enforce the JSON Schema of the contract while the model writes; if one refuses a schema, the request goes out in plain JSON mode (ADR-060).
- **Cap-aware routing.** An answer longer than a model's output cap goes to the strong model of the same provider (ADR-035).
- **An independent critic.** The critic never uses the model that wrote the text while the provider has another default model, unless you chose its model yourself. If there is no other, the review says so (ADR-059).
- **No silent substitution.** The artifact records the provider and model that really answered, and the interfaces show it.

## Evidence-backed research

Research agents plan, retrieve and synthesise under the control of code instead of using native function calling (ADR-005). Support for function calling differs across free models, and a loop in code is easier to bound and to test.

```mermaid
sequenceDiagram
    participant A as Research agent
    participant M as Model
    participant T as Tools (allowlisted)
    participant V as Contract
    A->>M: plan queries for the brief
    M-->>A: a few queries
    A->>T: search (allowlisted, counted in the budget)
    T-->>A: Evidence records (id, source, excerpt)
    A->>M: synthesise from the brief and the evidence, framed as data
    M-->>A: findings that cite evidence ids
    A->>V: does every external claim cite known evidence?
    V-->>A: accept, or ask for a repair
```

The user's own files and pages are evidence too. They are read before the run starts; an agent never fetches an address by itself (ADR-029). A campaign keeps its sources as text (ADR-071): `SourceService` stores them, every run gets them as the input `sources`, and all of them together have 6,000 bytes of a request, with their titles and addresses. `readings` in `domain/sources.py` divides these, for the step and for the page that says beforehand what is read. Without any evidence, from a tool or from the user, the agent works in **assumptions mode**: a claim that restates the brief is `user_provided`, every other one `model_assumption`, and a note of the step says so.

Tools are allowlisted per agent. Network tools accept only `http(s)` URLs, refuse private, loopback and link-local addresses on every redirect, honour `robots.txt`, and cap size, time and content type. They send no cookies or credentials and run no scripts.

## Memory and persistence

Every method that a user's request reaches takes a `Scope(org_id, user_id)`. Three things work without one: a browser session or the link of a member is found by its secret token, a member who signs in by the email address, and the senders of the webhook and of Buffer and Brevo take the due deliveries of every user. The members of a team share the scope whose data they work on. The scope then also has the name of the one who acts, for the log ([ADR-073](DECISIONS.md)).

| Store | Contents | Backends |
| --- | --- | --- |
| `RunStore` | Run records and checkpoints | In memory, JSON files, SQLite |
| `MemoryStore` | Brand profiles, campaign history, notes, full-text search (FTS5, with a `LIKE` fallback) | SQLite |
| `CampaignStore`, `AudienceStore`, `BrandCheckStore`, `SessionStore`, `MemberStore`, `DeliveryStore` | Campaigns, content versions, saved audiences, which runs were brand checks, browser sessions, the members of a team and what goes to the webhook, Buffer and Brevo, in the same file as the memory | SQLite |
| `FactStore`, `SourceStore`, `ReviewStore`, `ActivityStore` | Facts, sources, approvals and marks, and the activity log of campaigns, in the same file | SQLite |
| `PerformanceStore` | Imported results, targets and the landing page of a campaign, in the same file | SQLite |
| `OptionStore`, `AssistantStore`, `LearningStore`, `WorkflowStore` | Options that wait for a choice, the conversation with the assistant, answered suggestions of banned words, and custom workflows, in the same file | SQLite |

The database is in SQLite's write-ahead mode. The stores of the campaigns share one connection for writing and one for reading, so reading never waits for a write of this or another process. The memory and a SQLite run store use connections of their own. `services/backup.py` puts all of the stores that are on disk into one file, and back ([ADR-065](DECISIONS.md)).

Threads of the server send what is due: one to the [webhook](WEBHOOK.md) (`services/webhooks.py`), and one to [Buffer and Brevo](CONNECTORS.md) (`services/connectors.py`). A thread runs only if its destination is set up. They take the deliveries from the database (`services/deliveries.py`), so a request never waits for a receiver, and a restart loses none ([ADR-064](DECISIONS.md)). Buffer and Brevo cannot recognise a repeat. A request to them is noted before it leaves, and is not repeated if nobody knows what became of it ([ADR-070](DECISIONS.md)).
- Retrieved memory enters prompts as framed data, never as instructions.
- Secrets are redacted before anything is stored.
- `memory forget --yes --runs` deletes everything of the local user. A user with an API key deletes campaigns, brands and audiences one by one.
- The public demo stores no visitor data on the server; its state lives in the browser session (ADR-008).
- A run is saved when a step, an event or its usage changed, not while it waits for a model.
- A list of runs reads a small summary of each, which the stores keep beside the records. A record that cannot be read is left out, counted and named; it never hides the others.
- The memory database reports a locked, full or damaged file as `MemoryStoreError`. A finished run stays finished when its history cannot be written.
- The campaign tables come with numbered migrations. They run in one transaction, after a copy of the file was written next to it (ADR-042).
- The brands are a table of the memory store, and the summaries of runs are a column of the SQLite run store. Each of the two stores adds a column that came later to an older file by itself, when it opens the file.
- A Postgres store is deferred until it can be tested against a real database (ADR-031).

## Interfaces

- **CLI.** `plan`, `execute`, `runs`, `workflows`, `agents`, `memory`, `bench`, `claims`, `serve`, `members`, `backup` and `restore`, plus `run` and `batch` for the classic pipeline. Data goes to stdout and logs to stderr, so `--json` output can be piped.
- **Streamlit app.** Each studio is a set of workflow templates shown by shared views (ADR-018). Users see the plan before they approve a run, then each step's inputs, output, evidence, usage and errors.
- **HTTP API.** `/api/v1` for runs and `/api/v2` for campaigns, with typed requests and responses ([API.md](API.md)). Runs execute in background threads of one process. An API key or a browser session is required, and each key is its own tenant. `api/gate.py` finds out who asks, before the body is read. `api/permissions.py` says for every endpoint what it needs; one without a line there is refused.
- **Campaign app.** The brief with the sources of the campaign, the plan and its approval, the fact sheet, the run, the texts, each with a form, its versions, a comparison, its approval and an export, the launch check, the brand check, the calendar by week or as a list, the results from files, Google Analytics, Buffer and Brevo, the brands, with words that you keep removing, the saved audiences, and the assistant in a panel next to every page of a campaign. The form of a text follows the limits that come with it, and the server checks a draft while someone types (ADR-050). Its page **Runs** shows every run in detail, takes the decision about a step that waits, and says how much of the texts people keep. **Deliveries** lists what was sent to the webhook, Buffer and Brevo, **Strategy** shows what the runs found out and on what basis, **History** what happened to a campaign, and **Settings** how the server is set. It is a React app in `web/` that uses only `/api/v2`, and FastAPI serves its build. Its look is plain CSS on one set of variables, in light and dark (ADR-069). A browser signs in with a key, with the password of a member (ADR-073), or with the link that `campaign-forge serve` prints on your own computer (ADR-043). It offers only what the role of its user allows (`lib/may.ts`).
- **Preview.** The same app as files for a static host, without a server. A recorded sample campaign answers in the place of the API (`web/preview/`, ADR-068).
- **Settings.** Each entry point builds `Settings` itself, from arguments, environment variables and `.env`. A key is read only when a model call needs it, so importing the package never fails for lack of one.

## The classic pipeline

The template `classic-campaign` is a fixed chain of four agents: research, copywriter, art director, manager. It has a small API of its own: `CampaignWorkflow`, `CampaignBrief`, `CampaignResult`, `CopyContent`, `LLMClient`, `load_briefs`, the exception classes, and the commands `run` and `batch` with their output files. This is also the public API of version 1, so code and scripts written for 1.x run unchanged.

`CampaignWorkflow.run()` executes the template, whose steps are the `legacy.*` agents, and maps the artifacts to a `CampaignResult`. `run_batch()` runs many briefs in a thread pool; an error is captured on its own result, so one failure does not stop the batch, and results come back in input order. An object shaped like `LLMClient` can be passed in; an adapter turns it into a provider.

Deprecations are announced in the [changelog](../CHANGELOG.md) and removed no earlier than the next major version.

## Security

[SECURITY.md](SECURITY.md) has the threat model and the controls. The points that shape the architecture:

- Untrusted text (briefs, files, fetched pages, memory, model output) is framed as data.
- Tools are allowlisted per agent, and no generated code is executed.
- Secrets are redacted from logs, errors, run records, exports and memory.
- Every run has a budget, and the public demo adds caps per session and per day.

## Observability

- **Events.** `run_started`, `run_finished`, `step_started`, `step_finished`, `llm_call_finished`, `tool_call_finished`, `provider_fallback`, `approval_requested` and `warning` feed the CLI's progress display, the Run Inspector, the API's status endpoint and the run history. A subscriber that raises is logged and skipped; it cannot break the run.
- **Usage.** Provider, model, tokens, latency and retries are recorded per call.
- **Logs** use the `campaign_forge` logger and go to stderr through a redaction filter. The library never configures the root logger. With `CF_LOG_FORMAT=json` each line is a JSON object and every run event becomes one (`orchestration/run_log.py`), with the names of the OpenTelemetry GenAI conventions where they fit. The API gives each request an id that is in its answer and in its log lines (`api/request_log.py`, ADR-063).
- OpenTelemetry export is not implemented. Nothing is sent anywhere; whoever wants the data collects the log lines.

## Testing and evaluation

The test suite is offline: providers are faked, HTTP is mocked, and the Streamlit pages run headlessly with `AppTest`. The campaign app has component tests, and browser tests that go through the whole path against the real server with the offline demo, with an accessibility check of every page. The evaluation suite (`evals/`, `campaign-forge bench` and the Evaluation Lab) runs workflows over a corpus of briefs and an injection set, and scores each result with the same deterministic checks the critic uses. It runs offline in CI against stored baselines, or live against a provider ([BENCHMARKS.md](BENCHMARKS.md)).

## Deployment

```mermaid
flowchart LR
    GH["GitHub repository"] --> CI["GitHub Actions<br/>offline checks"]
    CI -.->|"started by hand"| PREV["GitHub Pages<br/>preview of the campaign app"]
    GH --> SCC["Streamlit Community Cloud"]
    SCC --> DEMO["Demo mode<br/>offline responder, no key"]
    SCC --> LIVE["Live mode (ADR-037)<br/>owner's or visitor's key,<br/>capped"]
    LIVE --> LLM2[("Groq free tier")]
    DEV["Local or Docker"] --> CLI3["CLI, Streamlit app, campaign app"]
    DEV --> API3["FastAPI and SQLite"]
```

The free host sleeps, has no lasting disk and runs one process ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)). So the public app is stateless, starts in demo mode, runs workflows step by step with checkpoints in the session, and assumes no background worker. [DEPLOYMENT.md](DEPLOYMENT.md) has the steps.

## Known risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Free quotas are small for multi-agent runs | Runs pause midway | Budgets, `max_tokens` per agent, checkpoints and resume, demo mode by default |
| Free-tier terms change | The policy becomes wrong without notice | Provider facts live in profiles, and are read again as [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md) says |
| Free providers may use prompts to improve their products | Visitors' data is exposed | A visible notice; visitors' keys are never stored |
| Small models vary in what they return | Contracts fail | Structured output, repairs, critic review, live evaluations |
| Fabricated research | Lost trust | Citations are checked against the evidence; assumptions are labeled |
| Abuse of the public demo | The daily quota is drained | Caps per session and per day, the visitor's own key as an option |
