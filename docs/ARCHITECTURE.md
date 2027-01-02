# Architecture

How Campaign Forge is built: its layers, the data that moves between them, and the rules that the
workflow engine keeps. The reasons behind each choice are in the [decision records](decisions/).

- [Goals and non-goals](#goals-and-non-goals)
- [System context](#system-context)
- [Layers](#layers)
- [Core concepts](#core-concepts)
- [Orchestration engine](#orchestration-engine)
- [Run lifecycle](#run-lifecycle)
- [Providers](#providers)
- [Evidence-backed research](#evidence-backed-research)
- [Campaigns](#campaigns)
- [Memory and storage](#memory-and-storage)
- [Interfaces](#interfaces)
- [The classic pipeline](#the-classic-pipeline)
- [Observability](#observability)
- [Testing](#testing)
- [Known risks](#known-risks)

## Goals and non-goals

Goals:

- **One engine, many workflows.** A workflow is data: a list of steps over a registry of specialised
  agents. A campaign, an SEO pack or a performance review needs no orchestration code of its own.
- **Typed boundaries.** Inputs, model answers, artifacts and settings are validated with Pydantic.
- **Explicit provenance.** Every factual claim says whether it comes from the user, from evidence that a
  tool retrieved, from stored memory, from the model's own knowledge, or from a calculation.
- **Bounded runs.** Model calls, tokens, tool calls, time, revisions and repairs have hard limits.
- **Free tiers are enough.** Every feature runs on free plans
  ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)). Without a provider, a labeled offline demo with fixed
  answers runs the same workflows.
- **A small core.** The core is a library with few dependencies. The HTTP API, which also serves the
  campaign app, is an optional extra.

Non-goals:

- **No acting in the world.** The system does not publish posts, send email, manage ad accounts or spend
  money. Its outputs are exports and, if the owner of the server sets them up, a signed webhook, Buffer
  and Brevo. A person sends each approved text. It arrives in Buffer and Brevo as a draft; a person can
  also schedule a post in Buffer for its day ([ADR-070](decisions/0070-buffer-and-brevo-drafts.md)).
- **No paid data.** Search volumes, traffic and figures about competitors come only from data that the
  user supplies, or from the user's own accounts at Google Analytics, Buffer and Brevo.
- **No image generation.** The system writes prompts for image generators.
- **No distributed execution.** The engine runs in one process.
- **No open-ended loops.** The planner chooses among validated workflows; agents hold no free
  conversations with each other ([ADR-002](decisions/0002-deterministic-workflow-graph.md)).

## System context

```mermaid
flowchart LR
    Marketer["Marketer"] --> WEB["Campaign app<br/>(React)"]
    WEB --> API["HTTP API<br/>(FastAPI)"]
    Integrator["Integrator"] --> API
    Dev["Developer"] --> CLI["Command line"]
    Dev --> LIB["Python library"]
    API --> CORE["campaign_forge<br/>engine, agents, services"]
    CLI --> CORE
    LIB --> CORE
    CORE --> LLM[("Model providers<br/>Groq, Gemini, Mistral, Cloudflare")]
    CORE --> SRC[("Research sources<br/>user files and pages, Wikipedia, Tavily")]
    CORE --> STORE[("Storage<br/>SQLite, JSON files")]
    CORE --> EXP["Exports<br/>Markdown, HTML, JSON,<br/>CSV, iCalendar, ZIP"]
    CORE -->|"approved texts,<br/>if set up"| OUT["Webhook receiver,<br/>Buffer, Brevo"]
    GA["Google Analytics,<br/>Buffer, Brevo"] -->|"results,<br/>if set up"| CORE
```

The campaign app is a browser app and uses the API like any other client. No entry point contains
business logic.

## Layers

Imports point downward only: a module imports from its own layer or from a lower one.
`tests/security/test_architecture.py` reads every import with the standard library's `ast` and fails on a
violation.

| Layer | Modules in `campaign_forge` | Contents |
| --- | --- | --- |
| 6 Interfaces | `cli*`, `api`, `__main__` | Command line and HTTP service. The campaign app is in `web/`, outside the package; its build goes to `web_dist`. |
| 5 Orchestration and services | `orchestration`, `services`, `workflow`, `exports` | Engine, templates, planner and run stores; campaigns, sessions, background runs and the Evaluation Lab; the classic pipeline; renderers |
| 4 Agents and evaluation | `agents`, `evaluation` | The agent library and its output contracts; deterministic checks, datasets, the offline responder |
| 3 Core | `core` | `AgentSpec`, `AgentRegistry`, `RunContext`, `Budget`, events |
| 2 Capabilities | `providers`, `tools`, `llm`, `memory`, `storage` | Model providers and routing; search, fetching and outside services; the SQLite stores and their migrations |
| 1 Configuration | `config`, `loaders` | Settings, reading of user files |
| 0 Domain and security | `domain`, `models`, `security`, `parsing`, `exceptions`, `logging_config` | Artifacts, claims, evidence, scope; framing, redaction, URL safety; the exception hierarchy |

The same test keeps these rules:

- No module calls `eval`, `exec`, `compile`, `__import__`, `os.system` or `os.popen`, or imports
  `subprocess`, `pickle` or `marshal`.
- `fastapi` and `starlette` are imported only in `api`, and `uvicorn` only in `api/__main__.py`.
- The API imports services, settings, exceptions, domain types, exports, security helpers and a few
  definitions. It does not import the engine, the stores or the providers.

## Core concepts

**Brief.** `CampaignBrief` is the input of most workflows. It is immutable, refuses unknown fields and
bounds the length of each one, so an extreme brief cannot inflate a prompt. Objective, budget, duration,
key messages, exclusions and the language of the texts are optional
([ADR-058](decisions/0058-brief-options-and-claim-rules.md)). A field that is not set leaves no trace in
a prompt. A brand profile and the user's own sources are separate, optional inputs.

**Artifact.** Agents exchange artifacts and nothing else
([ADR-004](decisions/0004-typed-artifacts-with-provenance.md)).

| Field | Meaning |
| --- | --- |
| `id`, `created_at` | Unique id and UTC timestamp |
| `kind` | Namespaced, versioned type, for example `research.audience@1`. Each kind has one Pydantic model. |
| `data` | The validated payload as JSON data |
| `claims` | Statements, each with a basis and the ids of its evidence |
| `evidence` | The evidence that the claims cite, so that the artifact can be checked on its own |
| `produced_by` | Agent id and version, prompt version, provider, model, and the provider it fell back from |
| `usage` | Prompt and completion tokens |
| `language` | The language of the texts, if the brief names one |

**Claim and evidence.** The basis of a claim is `user_provided`, `external_source`, `stored_memory`,
`model_assumption` or `derived`. Only code creates `Evidence` records (source, title, excerpt, retrieval
time, content hash), from search results and from the user's sources; models never do. A claim with the
basis `external_source` must cite evidence that exists in the run. A citation that the model invents
fails validation.

**Agent.** An agent is a contract (`AgentSpec`) and a stateless function from inputs to one artifact. The
contract names the inputs, the output kind, the allowed tools, the class of model and the limits. The
[agent catalog](AGENT_CATALOG.md) has every field and every agent. Another package can add agents through
the entry-point group `campaign_forge.agents`, without a change to the engine.

**Workflow definition.** A versioned graph without cycles, of 1 to 50 steps, that serialises to JSON.
Built-in templates are written in Python; custom workflows are JSON
([ADR-015](decisions/0015-json-workflow-definitions.md)). A step has:

| Part | Meaning |
| --- | --- |
| `agent`, `inputs` | The agent, and for each of its inputs the run input or the earlier step that it comes from. This is a data dependency: a missing required input skips the step, a missing optional one is left out. |
| `after` | Only an order: the step waits until the named steps have finished, whatever their outcome |
| `when` | A condition on the inputs of the run or on an earlier output. It is a fixed set of comparisons, not code. |
| `review` | A critic, a threshold and a number of revisions |
| `approval` | The run stops here for a person |
| `optional` | The run can complete although this step failed |
| `retries`, `timeout_s` | 0 to 2 retries, and the time limit of the step |

**Scope.** `Scope(org_id, user_id)` names whose data a call works on. Each API key is a scope of its own;
the members of a team share one ([ADR-073](decisions/0073-team-workspace-and-roles.md)). The command line
and `campaign-forge serve` use the local scope.

## Orchestration engine

```mermaid
flowchart TB
    S(["Start or resume"]) --> V{"Definition and<br/>inputs valid?"}
    V -- no --> F(["Refused with the problems:<br/>no run is created or changed"])
    V -- yes --> R["Ready steps, up to max_parallel"]
    R --> X["Agent runs: model calls<br/>through budget and router"]
    X --> O{"Answer meets<br/>its contract?"}
    O -- "no, repairs left" --> X
    O -- "no" --> SF["Step fails, steps that<br/>need it are skipped"]
    O -- yes --> RV{"Reviewed, below the threshold,<br/>revisions left?"}
    RV -- yes --> X
    RV -- no --> AP{"Approval required?"}
    AP -- yes --> W(["Waits for a person"])
    AP -- no --> CK["Checkpoint"]
    SF --> CK
    CK --> M{"More steps?"}
    M -- yes --> R
    M -- no --> E(["Completed or failed,<br/>finished artifacts kept"])
```

`tests/test_engine.py` tests these rules; the reasons are in
[ADR-022](decisions/0022-engine-semantics.md).

1. **Ready-set scheduling.** A step is ready when every step that it depends on has finished. Independent
   ready steps run in parallel, in threads, up to `max_parallel`.
2. **Failure isolation.** A failed step skips only the steps that need its output. The run keeps the
   finished artifacts, and fails only if a required step failed, was skipped for a missing dependency, or
   did not run.
3. **Bounded work.** A thread-safe `Budget` counts calls, tokens, tool calls, time, revisions and
   repairs. A call whose token limit could exceed what is left is refused before it is made. A call that
   the provider refuses counts too.
4. **Review.** The critic answers yes/no questions, and code computes the score. A revision gets the
   notes of the critic and the version that they are about. The version with the best score is kept, so a
   revision never makes a step worse. If that score stays below the threshold, the step is accepted with
   a note. If the critic gives no usable answer, the text is kept without a score and with the note that
   it was not reviewed.
5. **Pause instead of loss.** An exhausted quota, a rate limit that outlasts its retries, an exhausted
   budget or a person pauses the run. The affected step returns to pending, finished steps stay finished,
   and the record has a hint in `resume_after`. A resumed run gets a fresh budget.
6. **Approval gates.** A step marked `approval` waits for a person, who approves its output, edits it, or
   rejects it. A rejection cancels the run. Other branches carry on while it waits.
7. **Cooperative cancellation.** A token is checked before each step and each model call. A step that
   exceeds its timeout is given up: its token is set, and its thread ends at the next model call. The
   request timeout bounds a request in flight.
8. **Resume without repetition.** A step has a fingerprint of its agent, its critic and what its inputs
   say. A resume keeps the results whose fingerprint still matches, and runs what changed, failed or
   never ran. Steps can also be named to run again, together with those that depend on them.
9. **Reuse.** A new run can take over finished steps of earlier runs that have the same fingerprint,
   models and research tools, as long as nothing before them runs again. This is decided before the first
   step, so it can be shown before anyone approves the run. The record names the run that made the step
   in `reused_from`. Campaigns use it; other runs start from nothing
   ([ADR-051](decisions/0051-new-run-takes-over-valid-steps.md)).

Only the main loop changes the run record. Worker threads run agents and return results.

Limits of a workflow definition that sets none of its own:

| Limit | Default |
| --- | --- |
| Model calls per run | 40 |
| Tokens per run | 60,000 |
| Time per run | 600 s |
| Tool calls per run | 20 |
| Revisions and repairs per run | 10 each |
| Parallel steps | 3 (1 to 8) |
| Review | Threshold 0.70, 1 revision (0 to 3) |
| Time per step | That of its agent, normally 900 s |

**Planning.** `campaign-forge plan` and `execute auto` choose a workflow for a brief. The rule-based
planner is deterministic and works offline. The model planner may only choose a template that a brief
alone can start, and leave out optional steps that have no condition. Code validates its proposal, and
the rules decide if it is rejected. In the campaign app the same agent suggests a type of campaign on
request, and a person decides ([ADR-072](decisions/0072-suggested-campaign-type.md)).

## Run lifecycle

The diagram has every transition that `orchestration/state.py` allows. Any other raises `RunStateError`.

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> PLANNING
    PENDING --> CANCELLED
    PLANNING --> RUNNING
    PLANNING --> FAILED
    PLANNING --> CANCELLED
    RUNNING --> RUNNING: resumed after a crash
    RUNNING --> WAITING_FOR_APPROVAL: approval gate
    RUNNING --> PAUSED: quota, rate limit, budget or a person
    RUNNING --> COMPLETED: required steps succeeded
    RUNNING --> FAILED: a required step failed
    RUNNING --> CANCELLED
    WAITING_FOR_APPROVAL --> RUNNING: approved or edited
    WAITING_FOR_APPROVAL --> CANCELLED: rejected
    PAUSED --> RUNNING: resume
    PAUSED --> CANCELLED
    FAILED --> RUNNING: resume
    FAILED --> CANCELLED
    COMPLETED --> [*]
    CANCELLED --> [*]
```

A step is `pending`, `running`, `succeeded`, `failed`, `skipped`, `waiting_for_approval` or `cancelled`.
A skipped step has a reason: its condition was false, it was disabled, a dependency failed, or it was not
asked for.

A run record holds the id, the scope, the workflow definition, the status, the state and artifact of each
step, the last 500 events, errors, usage against the limits, and timestamps. It is everything that is
needed to inspect, resume, approve or cancel the run. It is saved when a step, an event or the usage
changed.

The server and the command line take a file lock for each run that they execute. The operating system
releases it when the process ends, so a run that nobody executes is recognised and can be resumed
([ADR-052](decisions/0052-light-polling-and-a-run-lock.md),
[ADR-082](decisions/0082-command-line-run-lock.md)). A program that uses `WorkflowEngine` directly takes
no lock.

## Providers

One class, `OpenAICompatibleProvider`, speaks to every vendor. A profile holds what differs: base URL,
key variable, models per class, output caps, support for JSON and for schemas, and whether a free plan
exists ([ADR-003](decisions/0003-one-openai-compatible-provider.md)). `FakeProvider` answers in tests and
in the offline demo.

- **Route.** The provider of a call is the first of: an override for the run, `CF_AGENT_OVERRIDES`, the
  preference of the agent, the global provider. With `CF_FREE_ONLY`, a provider without a free plan is
  refused. Settings are in [CONFIGURATION.md](CONFIGURATION.md).
- **Long answers.** An answer longer than the output cap of a model goes to the strong model of the same
  provider ([ADR-035](decisions/0035-cap-aware-routing.md)).
- **Waiting for a turn.** Where a profile knows the requests per minute of a model, the router waits for
  its turn instead of running into the limit
  ([ADR-079](decisions/0079-waiting-for-the-provider-minute.md)).
- **Structured output.** The router asks for JSON, validates it against the contract, and sends a bounded
  number of repair requests that name every problem. Groq and Gemini also enforce the JSON Schema while
  the model writes; if one refuses a schema, the request goes out in plain JSON mode
  ([ADR-060](decisions/0060-provider-enforced-answer-shape.md)).
- **An independent critic.** The critic does not use the model that wrote the text while the provider has
  another default model, unless the user chose its model. If there is no other, the review says so
  ([ADR-059](decisions/0059-critic-on-another-model.md)).
- **No silent substitution.** An artifact records the provider and the model that answered, and the
  interfaces show them.

| Error | What happens |
| --- | --- |
| Rate limit, timeout, provider unavailable | Bounded retries with growing waits that honour `Retry-After`. Then a fallback from `CF_FALLBACK_PROVIDERS` answers. Without one, a rate limit pauses the run, and the others fail the step. |
| Daily or monthly quota exhausted | No retry. A listed fallback answers, or the run pauses. |
| Key refused, bad request | The call is not repeated, and the step fails. |
| Answer cut off at the token limit, or invalid JSON | Asked for once more, in fewer words and with more room. Then the step fails with a message that says what to change. A cut-off answer is never saved as complete. |
| Empty or filtered answer | The step fails with a message that says what to change. |

## Evidence-backed research

Code controls the research loop, not the function calling of a model. Support for function calling
differs between free models, and a loop in code is easier to bound and to test
([ADR-005](decisions/0005-engine-driven-research-loop.md)).

1. The agent asks the model for search queries. It uses two at most.
2. Code calls the allowed search tools and turns the results into evidence records: three results for
   each query, 700 characters each.
3. The model answers from the brief and from at most eight evidence records, which are framed as data.
4. The contract checks that every external claim cites evidence that exists. If one does not, the model
   gets a repair request.

A search tool that fails leaves a warning, not a failed step. The user's own files and pages are evidence
too ([ADR-071](decisions/0071-campaign-sources.md)). They are read before the run starts; an agent never
fetches an address. All sources of a run share 6,000 bytes of a request, with their titles and addresses,
or 3,000 for the keyword researcher and the blog writer.

Without any evidence the agent works in **assumptions mode**. A claim that restates the brief is
`user_provided`, every other one is a `model_assumption`, and a note of the step says so.

## Campaigns

A campaign lasts longer than a run ([ADR-041](decisions/0041-campaigns-beside-runs.md)). It has a name, a
type, a brief that may still have gaps, and a revision that every change raises.

```mermaid
flowchart LR
    B["Brief<br/>saved with a revision"] --> P["Plan<br/>dry run on the<br/>offline responder"]
    P -->|"a person approves<br/>this revision"| R["Run"]
    R -->|"outputs"| V["Content item<br/>version 1, 2, 3 ..."]
    V -->|"edit, change, restore"| V
    V --> X["Export, webhook,<br/>Buffer, Brevo"]
```

- **Versions.** Each deliverable of a run becomes a content item. Versions are only added: generated,
  edited, restored, copied from another campaign, corrected after a fact changed, changed on request or
  picked from options. A version keeps a digest of the brief and the brand that it was written from, so
  the app can mark it as outdated ([ADR-055](decisions/0055-brands-and-audiences.md)).
- **A change on request.** The agent that wrote a text can change it, or one part of it, as a person
  asks. For one part, the model returns only that part and code puts it in its place
  ([ADR-061](decisions/0061-change-one-text-on-request.md)).
- **Facts.** Only a person writes the fact sheet. Code compares the texts with it, with the figures in
  the brief and with the dates of the campaign. It marks figures that nothing backs, older values of a
  fact, unfilled gaps such as `[City]`, absolute properties such as "leak-proof", and items that repeat
  each other ([ADR-048](decisions/0048-fact-sheet-per-campaign.md)). Notes are computed when a text is
  read.
- **Approval and launch check.** A person approves a version. The launch check applies nine rules to all
  texts of a campaign, and one more for its brand
  ([ADR-049](decisions/0049-approval-dates-and-launch-check.md)). Claim rules by language are in
  [CLAIM_RULES.md](CLAIM_RULES.md). The activity log is written in the same transaction as the change
  that it describes.
- **Results.** Rows of imported files are stored as they were read. Sums, rates and comparisons are
  computed when they are asked for, and a missing number stays missing. Google Analytics, Buffer and
  Brevo can give results if the server allows it. What a website counted is never added to what the
  channels report ([RESULTS.md](RESULTS.md)).
- **The assistant** answers questions about one campaign and proposes changes. Code checks a proposal
  when it arrives and again when the user applies it, and then calls the same services as a click
  ([ADR-062](decisions/0062-assistant-proposes-user-applies.md)).
- **Learning from edits.** Code counts what people change in the texts and finds words that they keep
  removing. Only a person bans a word for a brand
  ([ADR-067](decisions/0067-counting-what-people-change.md)).
- **Deliveries.** A thread sends the due deliveries to the [webhook](WEBHOOK.md), another to [Buffer and
  Brevo](CONNECTORS.md). Each runs only if its destination is set up. They read their work from the
  database, so a request never waits for a receiver and a restart loses nothing.

## Memory and storage

| Store | Contents | Where |
| --- | --- | --- |
| Run store | Run records and checkpoints | JSON files by default; SQLite or memory with `CF_RUN_STORE` |
| Memory store | Brand profiles, campaign history and notes, with full-text search | The SQLite database |
| Campaign stores | Campaigns, versions, facts, sources, approvals, activity, audiences, brand checks, results, targets, options, conversations, custom workflows, browser sessions, members and deliveries | The same SQLite database |

- The database is in write-ahead mode. The campaign stores share one connection for writing and one for
  reading, so reading never waits for a write.
- The campaign tables have numbered migrations. They run in one transaction, after a copy of the file is
  written beside it ([ADR-042](decisions/0042-numbered-migrations.md)).
- Every method that a request reaches takes a scope. Only three lookups work without one: a browser
  session or an invitation by its secret token, a member by the email address at sign-in, and the due
  deliveries of all users.
- Secrets are redacted before text is stored, and retrieved memory enters a prompt as framed data.
- A record that cannot be read is left out of a list, counted and named. It does not hide the others. A
  finished run stays finished when its history cannot be written.
- One command puts everything on disk into one file, and another restores it
  ([ADR-065](decisions/0065-python-3-11-image-and-backups.md)). How deleted text leaves the file is in
  [SECURITY.md](SECURITY.md#deleting-for-good).
- There is no Postgres store ([ADR-031](decisions/0031-memory-on-sqlite.md)).

## Interfaces

- **Command line.** `plan`, `execute`, `runs`, `workflows`, `agents`, `memory`, `bench`, `claims`,
  `serve`, `members`, `backup` and `restore`, and `run` and `batch` for the classic pipeline. Data goes
  to stdout and logs to stderr, so that `--json` output can be piped.
- **HTTP API.** `/api/v1` has runs and `/api/v2` has campaigns ([API.md](API.md)). Runs execute in
  background threads of one process. `api/gate.py` finds out who asks, before the body is read.
  `api/permissions.py` says what each endpoint needs, and one without a line there is refused.
- **Campaign app.** A React app in `web/` that uses only `/api/v2`; FastAPI serves its build. The server
  sends the limits of each text and checks drafts, so the app holds no rules of its own
  ([ADR-050](decisions/0050-one-form-for-every-text.md)).
- **Preview.** The same app as files for a static host, with a recorded sample campaign in the place of
  the API. What a visitor changes stays in the browser tab
  ([ADR-068](decisions/0068-preview-without-a-server.md)).
- **Settings.** Each entry point builds `Settings` from arguments, environment variables and `.env`. A
  key is read only when a call needs it, so importing the package never fails for lack of one.

How to run each of them in production is in [DEPLOYMENT.md](DEPLOYMENT.md).

## The classic pipeline

The template `classic-campaign` is a fixed chain of four agents: research, copywriter, art director,
manager. It has a small Python API: `CampaignWorkflow`, `CampaignBrief`, `CampaignResult`, `CopyContent`,
`LLMClient`, `load_briefs` and the exception classes. Code written for version 1 runs unchanged
([ADR-023](decisions/0023-v1-workflow-on-the-engine.md)).

`CampaignWorkflow.run()` executes the template and maps its artifacts to a `CampaignResult`.
`run_batch()` runs many briefs in a thread pool and returns the results in input order. An error is kept
on its own result, so one failure does not stop the batch. An object shaped like `LLMClient` can be
passed in, and an adapter turns it into a provider.

## Observability

- **Events.** `run_started`, `run_finished`, `step_started`, `step_finished`, `llm_call_finished`,
  `tool_call_finished`, `provider_fallback`, `approval_requested` and `warning` feed the progress
  display, the API and the run record. A subscriber that raises is logged and skipped.
- **Usage.** Provider, model, tokens, latency and retries are recorded for each call.
- **Logs.** The logger `campaign_forge` writes to stderr through a redaction filter. With
  `CF_LOG_FORMAT=json` each line is a JSON object and every run event becomes one, with the names of the
  OpenTelemetry GenAI conventions where they fit. Each API request has an id that is in its answer and in
  its log lines.
- **No export.** Nothing is sent to an outside service; whoever wants the data collects the log lines
  ([ADR-063](decisions/0063-observability-without-a-service.md)).

## Testing

The test suite is offline: providers are faked and HTTP is mocked
([ADR-017](decisions/0017-no-live-model-calls-in-ci.md)). The campaign app has component tests, and
browser tests that go through the whole path against the real server with the offline demo.

The evaluation suite (`evals/` and `campaign-forge bench`) runs workflows over a corpus of briefs and a
set of injection attempts, and scores each result with deterministic checks. It runs offline in CI
against stored baselines, or live against a provider ([BENCHMARKS.md](BENCHMARKS.md)).

## Known risks

| Risk | Effect | What limits it |
| --- | --- | --- |
| Free quotas are small for multi-agent runs | Runs pause midway | Budgets, a token limit per agent, checkpoints and resume |
| Terms of free plans change | The policy and the profiles become wrong | Provider facts have a date and are read again as [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md) says |
| Free providers may use prompts to improve their products | Users' data is exposed | The plan of a campaign and the page Settings say what the provider does with submitted content |
| Small models vary in what they return | Contracts fail | Structured output, repairs, critic review, live evaluations |
| Fabricated research | Lost trust | Citations are checked against the evidence, and assumptions are labeled |
