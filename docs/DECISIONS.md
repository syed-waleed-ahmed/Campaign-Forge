# Architecture Decision Records

This file is an append-only log of the significant decisions behind Campaign Forge.

- A decision is never edited away. To change one, add a new ADR that supersedes it.
- **Status values:**
  - **Accepted**: consistent with the project brief; implementation may proceed.
  - **Proposed**: deviates from the project brief; awaiting the owner's approval.
  - **Superseded**: replaced by a later ADR.
- The records of November 2026 speak of the ten numbered sessions in which 2.0 was built, and of defects D1 to D21. The [plan](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/ROADMAP.md) and the [audit](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/PROJECT_AUDIT.md) they refer to are kept in the documentation of release 2.1.6.
- There is no ADR-045. The number was left out by mistake.

| ADR | Title | Status | Date |
| --- | --- | --- | --- |
| 001 | Evolve v1.1 in place; preserve its public API and tests | Accepted | 2026-11-10 |
| 002 | Deterministic workflow graph and a constrained planner, not autonomous loops | Accepted | 2026-11-10 |
| 003 | One OpenAI-compatible provider implementation plus vendor profiles | Accepted | 2026-11-10 |
| 004 | Agents communicate only through typed, versioned artifacts with claim-level provenance | Accepted | 2026-11-10 |
| 005 | Engine-driven "plan, retrieve, synthesise" research instead of native tool calling | Accepted | 2026-11-10 |
| 006 | Streamlit calls the core in-process; FastAPI is a separate optional service | Superseded by 076 | 2026-11-10 |
| 007 | Light core; heavy dependencies behind optional extras | Accepted | 2026-11-10 |
| 008 | The public demo stores no visitor data on the server | Accepted | 2026-11-10 |
| 009 | Threads, not asyncio | Accepted | 2026-11-10 |
| 010 | `FREE_ONLY` semantics, and no silent provider or model substitution | Accepted | 2026-11-10 |
| 011 | Numbers are computed by code, never by the model | Accepted | 2026-11-10 |
| 012 | Consolidate 37 requested agents into 28; build 11 in wave 1 | Accepted | 2026-11-10 |
| 013 | Revised session order | Accepted | 2026-11-10 |
| 014 | Keep v1 (Part I) and the target design (Part II) in one architecture document during migration | Accepted | 2026-11-10 |
| 015 | Workflow definitions in JSON plus Python templates; no YAML dependency | Accepted | 2026-11-10 |
| 016 | Python floor stays at 3.10 | Superseded by 065 | 2026-11-10 |
| 017 | Live LLM calls are never part of mandatory CI | Accepted | 2026-11-10 |
| 018 | UI studios are workflow templates over shared views | Superseded by 076 | 2026-11-10 |
| 019 | Groq, not Gemini, is the default provider for the public live mode | Accepted | 2026-11-10 |
| 020 | The v1 `LLMClient` facade is outside `FREE_ONLY` until the Session 2 migration | Superseded by 023 | 2026-11-10 |
| 021 | Pin `openai<3` until a deliberate migration to the 3.x SDK | Accepted | 2026-11-10 |
| 022 | Engine semantics left open by the design (ordering, accounting, review, pausing) | Accepted | 2026-11-10 |
| 023 | The v1 `CampaignWorkflow` runs on the engine; `FREE_ONLY` now covers v1 | Accepted | 2026-11-10 |
| 024 | CLI run storage and exit codes | Accepted | 2026-11-10 |
| 025 | Keep `openai<3` after evaluation; widen only after a live smoke test | Accepted | 2026-11-10 |
| 026 | Agent-library design: digests, contracts as code, critic capping, code-rendered report | Accepted | 2026-11-10 |
| 027 | Platform character limits are code configuration (hard versus recommended) | Accepted | 2026-11-10 |
| 028 | Groq default model: qwen/qwen3.8-27b (llama-3.1-8b-instant retired) | Accepted | 2026-11-10 |
| 029 | Research tools: search-only, citations bound to retrieved evidence | Accepted | 2026-11-10 |
| 030 | The free-tier operating envelope: output caps, truncation recovery, generous step timeouts | Accepted | 2026-11-10 |
| 031 | Memory on stdlib SQLite; Postgres deferred until it can be tested | Accepted | 2026-11-10 |
| 032 | Free-tier throughput: serialised requests, rate-limit auto-resume, long outputs on the strong model | Accepted | 2026-11-10 |
| 033 | The Streamlit app: tested view models in the package, thin page files, demo mode in session memory | Superseded by 076 | 2026-11-10 |
| 034 | The API: a service layer, one tenant per key, closed by default, in-process background runs | Accepted | 2026-11-11 |
| 035 | Cap-aware routing: long answers go to the provider's strong model instead of being truncated | Accepted | 2026-11-11 |
| 036 | Wave 2 and the Evaluation Lab: code-computed numbers, no invented data, dated benchmarks with baselines | Accepted | 2026-11-11 |
| 037 | Public live mode: isolated settings, caps tuned to measured runs, keys in session memory only | Superseded by 076 | 2026-11-11 |
| 038 | Four owner-key live runs per day (changes one cap of ADR-037) | Superseded by 076 | 2026-12-23 |
| 039 | Items over a hard limit are left out when the repair fails (extends ADR-027) | Accepted | 2026-12-24 |
| 040 | A revision starts from its draft, and the best version wins | Accepted | 2026-12-29 |
| 041 | Campaigns are stored beside the runs, with append-only content versions | Accepted | 2026-12-29 |
| 042 | Numbered migrations with a copy of the file first | Accepted | 2026-12-29 |
| 043 | `/api/v2` for campaigns, and browser sessions in the same gate | Accepted | 2026-12-29 |
| 044 | A React app for campaigns, next to the Streamlit app | Accepted | 2026-12-29 |
| 046 | Gemini has default models: Flash-Lite, with another model as critic | Accepted | 2026-12-29 |
| 047 | A listed fallback also answers during an outage (changes one rule of ADR-046) | Accepted | 2026-12-29 |
| 048 | A fact sheet for each campaign, compared with its texts by code | Accepted | 2026-12-29 |
| 049 | Approved versions, campaign dates, a launch check and an activity log | Accepted | 2026-12-29 |
| 050 | One form for every text, with its limits and notes from the server | Accepted | 2026-12-29 |
| 051 | A new run of a campaign takes over the steps that still hold | Accepted | 2026-12-29 |
| 052 | A run is followed with a light request, and a file lock says who executes it | Accepted | 2026-12-29 |
| 053 | Custom workflows are stored, and checked again when they are read | Accepted | 2026-12-29 |
| 054 | Managing campaigns: pages that miss nothing, copies, an archive, and one place for deletion | Accepted | 2026-12-29 |
| 055 | Brands and audiences for campaigns: one brand store, a check rule by rule, audiences as a copy | Accepted | 2026-12-29 |
| 056 | Results come only from files that the user imports | Accepted | 2026-12-29 |
| 057 | Files for other tools, and what they say about their origin | Accepted | 2026-12-29 |
| 058 | Optional fields in the brief, a language for the texts, and claim rules by language | Accepted | 2026-12-29 |
| 059 | The critic is another model than the writer, and answers yes/no questions | Accepted | 2026-12-29 |
| 060 | The provider enforces the shape of an answer where it documents that it can | Accepted | 2026-12-29 |
| 061 | One text changes on request, and code keeps the rest of it | Accepted | 2026-12-29 |
| 062 | The assistant proposes, code checks, the user applies | Accepted | 2026-12-29 |
| 063 | Runs are observed through their record and the log, not through a new service | Accepted | 2026-12-29 |
| 064 | A signed webhook for approved texts, sent when a person asks | Accepted | 2026-12-29 |
| 065 | Python 3.11, one image with the app, and backups in one file | Accepted | 2026-12-29 |
| 066 | Deleted text is written over at once | Accepted | 2026-12-29 |
| 067 | What people change in the texts is counted, and only a person draws a conclusion | Accepted | 2026-12-29 |
| 068 | The preview is the app itself on a recording, without a server | Accepted | 2026-12-29 |
| 069 | The campaign app has a navigation at the side, sheets and icons, still in plain CSS | Accepted | 2026-12-30 |
| 070 | Approved posts go to Buffer and approved emails to Brevo, as drafts | Accepted | 2026-12-30 |
| 071 | A campaign has sources of its own: text that its research reads as evidence | Accepted | 2026-12-30 |
| 072 | A model suggests the type of a campaign, and a person chooses it | Accepted | 2026-12-30 |
| 073 | A small team shares one workspace, with roles and a password for each person | Accepted | 2026-12-30 |
| 074 | Results can come from a service, after a look at them; the first is Google Analytics | Accepted | 2026-12-30 |
| 075 | Buffer and Brevo give the totals of what was sent there (changes one rule of ADR-074) | Accepted | 2026-12-30 |
| 076 | One app: the campaign app stays, the Streamlit app goes (changes one rule of ADR-044) | Accepted | 2026-12-30 |
| 077 | A refusal names the member who was first, and stored words of a service have no address (changes one rule each of ADR-070 and ADR-073) | Accepted | 2026-12-31 |
| 078 | One computer can open the app with Tailscale Funnel; the limits count an IPv6 network, and the server can say "HTTPS only" | Accepted | 2026-12-31 |
| 079 | A request to a model waits for its turn in the minute of the provider | Accepted | 2026-12-31 |
| 080 | An owner can delete the record of a run that no campaign has (adds a rule to ADR-073) | Accepted | 2026-12-31 |
| 081 | The doubts of the critic are shown where a text is approved, and they block nothing | Accepted | 2026-12-31 |
| 082 | The command line takes the lock of a run too (changes one rule each of ADR-063 and ADR-080) | Accepted | 2027-01-01 |

---

## ADR-001 Evolve v1.1 in place

- **Context.** v1.1 is healthy: every gate passes, it has 82 tests, 94% branch coverage, and accurate documentation (see [PROJECT_AUDIT.md](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/PROJECT_AUDIT.md)). Rewriting it would throw away proven resilience code and the regression suite.
- **Decision.** Keep the `src/campaign_forge` layout, the v1 public API, the CLI contract and the output format. Build the 2.0 engine alongside them, then turn `CampaignWorkflow` into a facade over the engine.
- **Consequences.**
  - The 82 existing tests must keep passing; any intentional change to a test is recorded in the changelog.
  - Some compatibility code (adapters) is carried until the next major version.

## ADR-002 Deterministic workflow graph and a constrained planner

- **Context.** Open-ended multi-agent conversations are hard to test, can loop and burn tokens, and do not fit free-tier quotas.
- **Decision.**
  - Workflows are validated DAGs.
  - The only loops are revision and repair cycles with hard caps.
  - The planner (rule-based by default; LLM optional) can only select a registered template, toggle its declared optional steps and set declared parameters. Its proposal is validated against the registry, and the default template is used if the proposal is rejected.
- **Consequences.**
  - Runs are reproducible and testable offline.
  - Planning is less "creative" than free-form autonomy. That is intentional.

## ADR-003 One OpenAI-compatible provider plus vendor profiles

- **Context.** All four target vendors (Groq, Gemini, Mistral, Cloudflare Workers AI) expose OpenAI-compatible chat endpoints (see [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)), and v1 already has a hardened OpenAI-compatible client.
- **Decision.**
  - Generalise `LLMClient` into an `OpenAICompatibleProvider`.
  - Capture vendor differences in data-only `ProviderProfile`s: base URL, key variable, model aliases, JSON support level, rate-limit and quota message patterns, free-tier flag and data-use notice.
  - Add a native SDK only if a required feature is missing from a vendor's compatibility endpoint, and record that as a new ADR.
- **Consequences.**
  - No new dependencies, and one well-tested transport.
  - Vendor quirks (for example Gemini's `json_schema` limitations) are handled in profiles and covered by contract tests.

## ADR-004 Typed artifacts with claim-level provenance

- **Context.** v1 passes positional arguments between agents and does not label assumptions. 2.0 needs pluggable agents and honest research.
- **Decision.**
  - Agents exchange only `Artifact`s with a namespaced, versioned `kind` and a Pydantic payload.
  - Claims carry a `basis` (user-provided, external source, stored memory, model assumption, derived).
  - External claims must cite evidence IDs created by tools.
- **Consequences.**
  - Agents are replaceable without touching the orchestrator.
  - A fabricated citation fails validation.
  - Agents carry slightly more schema code.

## ADR-005 Engine-driven research loop

- **Context.** Native function calling differs across free-tier models and is hard to bound.
- **Decision.**
  1. The research agent emits a structured `ResearchPlan`.
  2. The engine executes the allowlisted tools.
  3. The agent synthesises from the resulting evidence.
  4. The number of rounds is bounded (default: 1).
- **Consequences.**
  - Works on any model that can produce JSON.
  - Easy to test with mocked tools.
  - Fewer adaptive multi-hop searches.

## ADR-006 Streamlit calls the core in-process

- **Context.** Free Streamlit hosting runs one app process, and running a second server there is not supported.
- **Decision.**
  - The Streamlit app imports the library directly.
  - FastAPI is a separate optional service for local or Docker use.
  - Both use the same core, and neither contains business logic.
- **Consequences.**
  - The free public demo depends only on Streamlit Community Cloud.
  - The API is demonstrable locally, but is not part of the hosted demo.

## ADR-007 Dependency policy

- **Decision.** The core keeps the current 5 runtime dependencies, plus an explicit `httpx`. Everything else lives behind extras: `[ui]`, `[api]`, `[db]`, `[research]`, `[otel]`, `[all]`. Each new dependency is justified in [TECH_STACK.md](TECH_STACK.md) before it is added.
- **Consequences.** Library users get a small install. The UI and API live in extras.

## ADR-008 No server-side visitor data in the public demo

- **Context.**
  - The Streamlit Cloud filesystem is not persistent.
  - Some free LLM tiers allow providers to use prompts to improve their products.
  - Storing visitor data creates privacy obligations.
- **Decision.** Public demo state lives in the browser session only. Persistence (SQLite or Supabase) is for local and self-hosted deployments.
- **Consequences.**
  - The demo's "history" lasts only as long as the browser session.
  - Brand Memory is demonstrated with session data or sample data.

## ADR-009 Threads, not asyncio

- **Decision.** Keep the synchronous transport with thread pools, both across campaigns (v1) and across independent steps (2.0).
- **Rationale.**
  - The work is I/O-bound.
  - The `openai` sync client is thread-safe.
  - Streamlit is synchronous.
- **Consequences.** An async client stays a possible later optimisation, not a requirement.

## ADR-010 `FREE_ONLY` and no silent substitution

- **Decision.**
  - `FREE_ONLY=true` by default. Only profiles and models marked free-eligible can run.
  - A fallback provider is used only when explicitly listed, and the provider and model that actually ran are recorded on every artifact and shown in the UI.
  - The documentation states clearly that Campaign Forge cannot see account billing, and advises using keys from accounts without billing attached.
- **Consequences.** A quota error pauses a run instead of quietly moving it to another model.

## ADR-011 Numbers are computed by code

- **Decision.** The following are computed in Python, never by the model:
  - budget allocations
  - character-limit checks
  - dates and calendars
  - sample sizes
  - performance ratios
  - ICE scores
  - SEO on-page measurements

  Models supply qualitative judgments and explanations.
- **Consequences.** Analytics outputs are verifiable and testable.

## ADR-012 Agent catalog consolidation

- **Context.** The project brief lists 37 agent names, and several overlap: CopywriterAgent / AdCopyAgent / LandingPageAgent, ArtDirectorAgent / VisualPromptAgent, ContentQualityAgent / CreativeReviewAgent / Critic. The prompt also forbids empty or duplicated agents.
- **Decision.**
  - Build 28 agents, each with a distinct output contract. The full mapping is in [AGENT_CATALOG.md](AGENT_CATALOG.md).
  - Wave 1 (Session 3, Milestone 1) has 11 agents.
- **Deviation.** The project brief's agent names are kept as aliases in the catalog, but not as separate classes. **Accepted by the owner on 2026-11-10** (instruction to continue with the plan as proposed).

## ADR-013 Revised session order

- **Context.** The project brief orders Memory (S4) before Tools (S5), and puts Security (S9) and Evaluation (S8) near the end.
- **Decision.**
  - Run Tools and Research as Session 4, then Memory as Session 5. Evidence-backed research is the largest credibility gap, and wave-1 research agents need it.
  - Build security primitives (untrusted-content framing, redaction, budgets) into Session 1, and eval coverage into every agent session. Sessions 8 and 9 deepen these; they do not introduce them.
  - Deploy demo mode as early as Session 6, to surface hosting constraints before Session 10.
- **Deviation.** Session numbering stays 0-10, but the content of Sessions 4 and 5 is swapped. **Accepted by the owner on 2026-11-10** (instruction to continue with the plan as proposed). See [ROADMAP.md](https://github.com/syed-waleed-ahmed/Campaign-Forge/blob/v2.1.6/docs/ROADMAP.md).

## ADR-014 One architecture document during migration

- **Decision.** [ARCHITECTURE.md](ARCHITECTURE.md) keeps the accurate v1 design (Part I) and adds the target design (Part II). Part I is folded into Part II as components land.
- **Consequences.** The README's architecture link stays truthful at every point of the migration.

## ADR-015 JSON workflow definitions

- **Decision.**
  - Built-in templates are Python.
  - User-defined workflows are JSON, validated by Pydantic.
  - No PyYAML in the core.
- **Consequences.** Definitions are machine-edited by the Workflow Builder rather than hand-written YAML.

## ADR-016 Python floor 3.10

- **Decision.** Keep `requires-python >= 3.10`, which matches the current venv and CI. Add 3.13 to CI in Session 1.
- **Context.** Streamlit Community Cloud supports every Python version that still receives security updates.

## ADR-017 No live LLM calls in mandatory CI

- **Decision.** CI uses `FakeProvider` and the offline eval only. Live evals are manual, or run as an opt-in scheduled workflow using repository secrets. Their results are recorded with date, provider and model, and never invented.

## ADR-018 Studios are templates over shared views

- **Context.** The project brief lists 16 UI pages. Seven of them are "studios" that would duplicate the same new-run, progress and output components.
- **Decision.**
  - Keep all 16 navigation entries.
  - Implement the studios as thin pages that pre-select workflow templates and render shared views.
  - The real view set is about 9: Dashboard, New Run, Run Inspector, History, Brand Memory, Agents, Workflow Builder, Evaluation Lab, and Settings and Health.
- **Deviation.** Same navigation as requested, less duplicated code. **Accepted by the owner on 2026-11-10** (instruction to continue with the plan as proposed).

## ADR-019 Groq as the public live-mode default

- **Context.** The project brief names Gemini as the primary LLM. Google's own terms, checked on 2026-11-10, say two things:
  - Free-tier data is used to improve Google products and may be reviewed by humans.
  - Only paid services may be offered to users in the EEA, Switzerland and the UK.

  A public demo serves anyone, from anywhere.
- **Decision.**
  - Groq is the default provider for the public live mode. It is already integrated, needs no card, and no regional restriction was found.
  - Gemini, Mistral and Cloudflare Workers AI are first-class configurable providers, for local use and for visitors' own keys.
- **Deviation.** **Accepted by the owner on 2026-11-10** (instruction to continue with the plan as proposed). Gemini remains fully supported; only the public default changes.

## ADR-020 The v1 `LLMClient` facade is outside `FREE_ONLY` until Session 2

- **Context.** `FREE_ONLY` is enforced by the 2.0 `ProviderRouter`. The v1 `LLMClient` still calls whatever `CF_BASE_URL` points at, which `.env.example` documents for OpenAI. Applying the policy there in Session 1 would break existing v1 setups mid-migration, before the engine that replaces them exists.
- **Decision.** In Session 1 the facade keeps v1 behaviour exactly. In Session 2, `CampaignWorkflow` moves onto the engine and router, so `FREE_ONLY` applies to the v1 entry points too. A paid endpoint will then need `CF_FREE_ONLY=false`, and that change is announced in `CHANGELOG.md`.
- **Consequences.** Until Session 2, the v1 CLI path can reach a paid endpoint if it is configured to. This is documented in `llm.py` and in [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md).

## ADR-021 Pin `openai<3` until a deliberate migration

- **Context.** v1.1 declared `openai>=1.30` with no upper bound. Session 1 ran the suite in a fresh Python 3.11 environment, which resolved `openai` 3.49.0. That major version replaced its `httpx` transport with a new `httpx2` package, and test collection failed because the tests build SDK errors from `httpx` objects (defect D10). Any fresh install, including CI, picks up the same version. The package code still type-checks against 3.x, but it has never been tested against it.
- **Decision.** Constrain the dependency to `openai>=1.30,<3` in `pyproject.toml` and `requirements.txt`. With the constraint, a fresh install resolves 2.54.0, and the full suite, mypy strict and the offline eval pass on Python 3.11 (and on 3.10 with 2.44.0).
- **Consequences.** We stay on the 2.x line until a planned migration (task S2-17). That migration must cover the transport change, the error constructors and every provider contract test.

## ADR-022 Engine semantics left open by the design

- **Context.** The T5 and T6 design did not settle several details that matter for correctness and for honest reporting.
- **Decision.**
  - **`after` versus inputs.** `after` is ordering only: wait until the named steps finish, whatever their outcome. An input binding is a data dependency. A required input whose source did not succeed skips the step, with reason `dependency`. An optional input from such a source is left out.
  - **Call accounting.** `llm_calls` counts every admitted call, including calls the provider refused. They still used up provider capacity.
  - **Review.** If a reviewed step's score is still below the threshold after `max_revisions`, the output is accepted with a note and the score is recorded. A bounded loop must end, and quality is reported, not hidden.
  - **Pausing.** Quota exhaustion, a rate limit too long to wait for, and an exhausted run budget all pause the run. The affected step returns to pending, every finished step is kept, and each resume gets a fresh budget.
  - **Extra transitions.** `FAILED -> RUNNING` (retry) and `FAILED -> CANCELLED` (abandon) are allowed in addition to the T6 diagram.
  - **Timeouts.** A step that times out is abandoned. Its cancel token is set, so its thread stops at its next model call.
- **Consequences.** These rules are encoded in `campaign_forge.orchestration` and tested in `tests/test_engine.py`.

## ADR-023 The v1 `CampaignWorkflow` runs on the engine (supersedes ADR-020)

- **Decision.**
  - The four v1 agents are wrapped as registered `legacy.*` agents, and `CampaignWorkflow` runs the `classic-campaign` template on the engine.
  - An injected v1 client, such as the tests' `FakeLLM` or an `LLMClient`, is adapted with `LegacyClientProvider`.
  - The v1 override keys (`manager`, `research`, ...) also match the `legacy.*` ids.
- **Consequences.**
  - The v1 signature, results and exception types are unchanged, and all 82 v1 test functions pass unmodified.
  - **Behaviour change:** `FREE_ONLY` now applies to `campaign-forge run` and `batch`. A paid endpoint such as OpenAI needs `CF_FREE_ONLY=false`. This is recorded in `CHANGELOG.md`.
  - Provider overrides in `CF_AGENT_OVERRIDES` now work for the v1 agents too.

## ADR-024 CLI run storage and exit codes

- **Decision.**
  - `campaign-forge execute` stores runs as JSON files under `CF_RUNS_DIR` (default `outputs/runs`, which is git-ignored with `outputs/`), checkpointed after every step.
  - Exit codes: `0` completed, `1` failed or cancelled, `2` configuration or validation error (as in v1), `3` needs action (paused, or waiting for approval).
  - The v1 `run` and `batch` commands keep no run history.
- **Consequences.** Paused or approval-gated runs survive the process and can be continued with `campaign-forge runs resume` or `runs approve`.

## ADR-025 Keep `openai<3` after evaluation; widen only after a live smoke test

- **Context.** Task S2-17 evaluated the 3.x SDK (3.49.0) in a fresh Python 3.11 environment:
  - the full test suite and mypy strict pass;
  - the real 3.x client constructs;
  - genuine `httpx2` rate-limit, timeout and auth errors map correctly through `OpenAICompatibleProvider` (including the `retry-after-ms` header).

  Nothing has been verified against a live API on 3.x, because live calls are not yet approved.
- **Decision.**
  - Keep `openai>=1.30,<3` for now.
  - The new provider tests import the SDK's HTTP module through `tests/sdk_http.py`, so they run on both majors (verified on 3.49 with `httpx` uninstalled).
  - Widen the pin to `<4` once `python scripts/provider_smoke.py --live` passes on 3.x. At that point, also switch the v1 test `tests/test_llm.py` to `tests/sdk_http.py`.
- **Consequences.** Migrating is a two-line change backed by evidence, not a guess.

## ADR-026 Agent-library design (wave 1)

- **Context.** Wave 1 has to produce trustworthy, checkable output on small free-tier models, within tight tokens-per-minute limits.
- **Decision.**
  - **Contracts.** Every agent returns a Pydantic contract whose validators hold the content rules (counts, limits, single-line prompts, calendar bounds). A violation is fed back through the bounded repair loop.
  - **Digests.** Upstream artifacts reach downstream prompts as compact digests, not full JSON.
  - **The critic** applies the deterministic checks first and caps its score at 0.40 on any critical failure. The model scores a kind-specific rubric 1-5, and code maps the scores to 0-1.
  - **The reporter** asks the model only for a six-section Markdown narrative, validated with one repair. Code appends the exact deliverables, the model assumptions, and what was not produced. The model never re-types the deliverables.
  - **`full-campaign`** reviews the core copy and the ads (threshold 0.7, one revision). Ads, social, email and visuals are optional steps, so one of them failing does not sink the campaign. The report lists what is missing.
  - **The default planner template** is now `full-campaign`. The v1 API keeps `classic-campaign`.
  - **CLI demo.** With `CF_PROVIDER=fake`, the CLI answers every agent with the deterministic offline responder and labels the output SIMULATED.
- **Consequences.**
  - Output is verifiable and cheap: an offline `full-campaign` run is 12 calls.
  - Live quality must still be measured (S3-05).

## ADR-027 Platform character limits are code configuration

- **Decision.** `campaign_forge.agents.schemas.PLATFORM_LIMITS` holds per-platform limits, each marked "hard" or "recommended":
  - hard: Google Search headline 30 and description 90; X post 280;
  - recommended: Meta, LinkedIn and TikTok guidance.

  Hard limits are enforced by the contract (ADR-039 says what happens when a repair does not help). Recommended limits only produce warnings on the artifact.
- **Consequences.**
  - Platforms change their rules, so the values are documented as commonly published limits, to verify before publishing.
  - Updating one is a one-line change, covered by tests.

## ADR-028 Groq default model: `qwen/qwen3.8-27b`

- **Context.** The first live provider check (2026-11-10) found that Groq has retired `llama-3.1-8b-instant`, the default since v1. Every live run failed with HTTP 404 (defect D11). Offline tests could not catch this.
- **Evidence.** A live probe of the remaining text models showed that all of them support JSON mode, report usage and return `finish_reason: stop`. The response headers show the free-tier limits are 8,000 tokens per minute and 1,000 requests per day per model. The `gpt-oss` models return hidden reasoning that counts as completion tokens; `qwen/qwen3.8-27b` does not and used about a quarter of the tokens for the same answer.
- **Decision.**
  - `DEFAULT_MODEL` and the Groq profile default are now `qwen/qwen3.8-27b`.
  - Groq aliases: `small` and `standard` map to `qwen/qwen3.8-27b`; `strong` maps to `openai/gpt-oss-120b`.
  - Provider profiles can attach per-model request parameters. `gpt-oss` models get `reasoning_effort: low`.
  - A 404 `model_not_found` error now tells the user how to list the available models.
- **Consequences.** `scripts/provider_smoke.py --live --models` is the routine check whenever a provider changes its catalog.

## ADR-029 Research tools: search-only, citations bound to retrieved evidence

- **Decision.**
  - **No model-chosen URLs.** Agents may only send model-proposed search *queries* to allowlisted search tools: Wikipedia (keyless, the default) and Tavily (when `TAVILY_API_KEY` is set). A model can never make the system fetch a URL.
  - **User URLs only.** URL fetching happens only for URLs the user supplies with `--sources`, before a run, through `SafeFetcher`. It re-checks every redirect for SSRF, honours robots.txt (RFC 9309 semantics), and caps size, time and content type.
  - **Citations are validated.** Citations are evidence ids. The output contract validates every cited id against the evidence actually retrieved in this run, so an invented citation is a repair error. Artifacts embed the evidence they cite, so they can be verified on their own; the `citations_verified` check does this.
  - **Named competitors only.** Competitor research may name only competitors that appear in the brief, the user's sources or the evidence.
  - **Fact checking.** The fact checker judges each externally sourced claim against its cited excerpts. The model returns only per-index verdicts, and code maps them back to the claims.
  - **Fallback.** With no evidence available, research agents work in labeled assumptions mode, where external claims are impossible.
- **Consequences.**
  - Research costs one extra planning call per research agent when tools are configured.
  - The public demo gets research without exposing a URL-fetching surface to visitors' prompts.
  - DNS rebinding between the URL check and the connection is a documented residual risk for user-supplied URLs (SECURITY.md). **Closed on 2026-12-29:** the connection now goes to the address that was checked (ADR-064).

## ADR-030 The free-tier operating envelope

- **Context.** The first live evals on Groq's free tier (2026-11-10) failed completely: v1 completed 0 of 10 briefs and `full-campaign` 0 of 2. The causes were measured, not guessed:
  - **Output-token cap.** `qwen/qwen3.8-27b` allows 1,000 output tokens per minute, and a request's `max_tokens` counts against it up front. A request above 1,000 is rejected outright as "Request too large". Throughput is therefore roughly one 800-token call per minute.
  - **Truncation.** Responses truncated at 800 tokens failed whole steps.
  - **Step timeouts.** Each 429 meant a wait of about 45 s, which pushed steps past their 120 s limit.
- **Decision.**
  1. **Clamp to the cap.** Provider profiles hold per-model `max_output_tokens` caps (Groq `qwen/qwen3.8`: 1,000), and requests are clamped to them.
  2. **Treat "Request too large" as a permanent error.** It is a `ProviderBadRequestError` that fails fast with advice, not a rate limit that retries and then pauses.
  3. **Recover from truncation once.** A truncated answer gets one concise re-ask. The brevity instruction is added to the last user message, so v1 clients still see two messages. The re-ask counts as a repair and is budgeted.
  4. **Generous step timeouts.** The default step timeout is now 900 s, and template wall-clock budgets were raised. Waiting out a rate limit is normal, not a hang.
  5. **Shorter long-output prompts.** The social calendar, email sequence and report narrative prompts now ask for less.
- **Consequences.**
  - A free-tier full campaign is slow (roughly 15 calls at about one per minute) but bounded.
  - Higher-throughput tiers, or other providers, simply skip the waits.

## ADR-031 Memory on stdlib SQLite; Postgres deferred until it can be tested

- **Context.** Session 5 needs brand profiles, campaign history and notes that persist between runs, are searchable, belong to exactly one tenant, and can be deleted completely. The roadmap names Supabase Postgres as the hosted option. No Postgres database is available to test against, and a Supabase project needs the owner's account.
- **Decision.**
  - **Storage.** `campaign_forge.memory` (layer 2) defines a scoped `MemoryStore` protocol. `SqliteMemoryStore` implements it with the stdlib `sqlite3` module, so there is no new dependency and no server. A file database uses WAL. `":memory:"` gives a store that lives only as long as the object, for tests and the public demo (ADR-008).
  - **Scope on every call.** Every query filters on `org_id` and `user_id`. No method reads across scopes. `delete_scope` removes a tenant's brands, documents and index entries in one transaction.
  - **Redaction before storage.** Every string written is redacted first: brand fields, titles, text and metadata values. That covers configured secret values and key-shaped strings. A test reads every table, the FTS shadow tables included, and asserts that no secret is present.
  - **Search.** FTS5 with BM25 ranking, title weighted above body, when the SQLite build has FTS5. Otherwise a LIKE scan ranked by term counts. Queries are reduced to quoted word tokens, so FTS5 syntax and LIKE wildcards in a query are inert. Writes made without FTS5 mark the index stale, and the next FTS5-capable open rebuilds it.
  - **Limits.** Per scope: 100 brands and 2,000 documents of at most 20,000 characters each.
  - **Runs.** `SqliteRunStore` (`CF_RUN_STORE=sqlite`) can share the memory file. It passes the same contract tests as the in-memory and JSON-file stores. JSON files stay the default.
  - **History.** A completed CLI run is remembered as a `campaign` document: the brief and a digest of each output, keyed by run id, so remembering it again replaces it. `CF_MEMORY_HISTORY=false` turns this off.
  - **Memory is data.** A brand profile reaches prompts only inside untrusted-data framing (label `brand profile`), like every other input.
  - **Postgres is deferred.** It will not ship until it can be tested against a real database. The protocol is the seam it will implement.
- **Consequences.**
  - Local and single-instance deployments get durable, searchable memory with zero setup.
  - Multi-instance hosting needs the Postgres store first.
  - LIKE-fallback search matches substrings, so it is less precise than FTS5. A test runs every store behaviour on both paths.

## ADR-032 Free-tier throughput: serialised requests, rate-limit auto-resume, long outputs on the strong model

- **Context.** The live runs after ADR-030 (2026-11-10) found three more limits:
  - **Parallel requests.** Two requests in flight under the 1,000 output-token/minute cap displaced each other until both exhausted their retries, and the run paused.
  - **Daily quota.** `qwen/qwen3.8-27b` also has a rolling daily quota of 200,000 tokens (from the 429 message). A day of development runs used it up: "Used 198869". Its retry hint (about 77 s) frees room for about one call, so resuming crawled.
  - **Long outputs.** The v1 manager's final brief overflowed 1,000 tokens even after the concise re-ask (D17). A live probe of `openai/gpt-oss-120b` (the `strong` class) returned 2,500 completion tokens in one request, with 11 reasoning tokens at `reasoning_effort: low`, at 8,000 tokens/minute and 1,000 requests/day. No 1,000-token output cap was hit.
- **Decision.**
  1. **Concurrency limit (D16).** Provider profiles carry `max_concurrency`, which bounds requests in flight (each attempt, not the backoff sleeps). Groq is 1. `CF_PROVIDER_CONCURRENCY` overrides it per provider, for example `{"groq": 4}` on a paid tier.
  2. **Bounded auto-resume (D18).** `WorkflowEngine.run_until_settled` resumes runs paused by a *rate limit*, waiting out the provider's hint. It stops after `max_resumes`, on a hint longer than `max_wait_s`, or on any other pause reason. Exhausted quotas and budget pauses are never auto-resumed. The CLI exposes it as `execute --auto-resume N`, and the live eval uses 3.
  3. **Long outputs on the strong class (D17).** `legacy.manager` (`max_tokens` 2,000) and `campaign_reporter` declare `ModelClass.STRONG`. On Groq that is `openai/gpt-oss-120b`, which is also a separate per-model daily quota, so a run's load is spread over two quotas. An explicit `CF_MODEL` still wins for every agent (v1 behaviour).
- **Consequences.**
  - A Groq free-tier day supports a handful of live full campaigns, not dozens.
  - The live acceptance runs (S1-02, S3-05) wait for the daily quota to refill, and are not marked passed until they do.

## ADR-033 The Streamlit app: tested view models in the package, thin page files, demo mode in session memory

- **Context.** Session 6 adds the web app (ADR-006: it calls the core in-process). Streamlit is a large, optional dependency. Its pages must still be type-checked and tested, the public demo must store nothing on the server (ADR-008), and the app must never run anything the user has not approved.
- **Decision.**
  - **Layout.** `campaign_forge.ui` (layer 6) holds the app:
    - `session.py` and `views.py` are plain Python (state, the DAG as Graphviz DOT, table rows, plan customisation, health) and are unit-tested without Streamlit;
    - `pages.py` renders with Streamlit. An architecture test makes it the only module allowed to import `streamlit`, so the library and CLI work without the `[ui]` extra.
  - **Pages.** `app/streamlit_app.py` defines the 16 navigation entries of ADR-018. Each page is a three-line file in `app/views/`. File pages let Streamlit's `AppTest` drive every page headlessly, and CI installs `[ui]` to run those tests.
  - **Modes.** `CF_UI_MODE=demo` is the default and the public mode: the offline responder, labeled SIMULATED, with an in-memory run store and an in-memory SQLite memory store per browser session, seeded with one sample brand. `CF_UI_MODE=local` uses the configured provider and the CLI's stores, and runs in a background thread with a page that refreshes every two seconds.
  - **Approval.** New Run shows the plan (graph, steps, optional-step toggles, budget) and starts only on "Approve and run". Approval gates, resume and cancel are in the Run Inspector.
  - **Model text.** No chain of thought is shown: providers strip inline `<think>` blocks before parsing or storage. Model text is rendered as Markdown without raw HTML, in the app and in the HTML export (markdown-it-py with `html` off).
  - **Deviation.** The roadmap's "recorded fixtures" are replaced by the deterministic offline responder for now. No live run has passed yet, so there is nothing faithful to record.
- **Consequences.**
  - The app starts with no keys and runs entirely offline in demo mode.
  - Streamlit Community Cloud deployment needs the owner's account. It is not claimed until it is deployed and smoke-tested (S6-12).
  - Live mode for the public deployment (owner key, per-session caps) is Session 9.

## ADR-034 The API: a service layer, one tenant per key, closed by default, in-process background runs

- **Context.** Session 7 adds the HTTP API from the project brief. The web app (local mode) already ran workflows in background threads, and the API needs the same. The roadmap's acceptance criteria are: no business logic in the API, `/health` passes in Docker, and the OpenAPI schema is published.
- **Decision.**
  - **Service layer.** `campaign_forge.services` (layer 5) is the one application layer:
    - `RunService` starts, tracks and controls runs (background threads, owner scopes, errors raised outside the engine's record, history, a cap on active runs);
    - `Platform` covers agents, workflows (built-in plus per-scope custom, validated against the registry), runs, providers and status.

    The web app's session now delegates to `RunService`. An architecture test limits the API's imports to the service layer and plain types.
  - **Authentication.** `X-API-Key` against `CF_API_KEYS`, compared in constant time. With no keys configured, the API answers 401 (closed by default). `/health` is open.
  - **Tenancy.** Each key maps to its own scope, derived from a hash of the key. A run that is still starting is visible only to its owner.
  - **Limits.** In-process sliding windows per key for requests and run starts (429 with `Retry-After`), plus a per-process cap on active runs (503).
  - **Errors.** One JSON error shape. Package exceptions map to status codes. Messages are redacted, and unexpected errors return a generic 500.
  - **Docker.** A non-root image with a healthcheck, and `compose.yaml` with SQLite on a volume, bound to localhost. Docker is not available on the development machine, so a CI job builds the image, runs it with the simulated provider, and runs `scripts/api_smoke.py` plus Docker's own health status.
  - **OpenAPI.** `docs/openapi.json` is generated by `scripts/export_openapi.py`, and a test fails when it drifts.
- **Consequences.**
  - The API is a single node: limits, custom workflows and background threads are per process (ADR-009).
  - A restart forgets custom workflows. Runs keep their checkpoints and can be resumed.
  - Starlette 1.x's TestClient prefers `httpx2`. Adding that dependency was refused, so the suite ignores only that one deprecation notice.

## ADR-035 Cap-aware routing: long answers go to the provider's strong model instead of being truncated

- **Context.** The first passing live `full-campaign` run (2026-11-11) still lost its social calendar. The step asks for up to 1,500 tokens, qwen3.8 allows 1,000 per request, and the answer was truncated even after the concise re-ask. The v1 research step failed the same way. ADR-032 had moved two agents to the strong class by hand; this generalises it.
- **Decision.** When a route's model comes from the profile's defaults, and the answer may be longer than that model's per-request output cap, the router uses the profile's strong model instead, if its cap allows the length. The switch is logged. The router learns the length from the request (`output_tokens`). The switch stays within the same provider and the same free tier. Explicitly configured models never change: `CF_MODEL`, `CF_PROVIDER_MODELS` and per-agent overrides. The v1 research step now allows 1,500 tokens (D19).
- **Consequences.** On Groq, the social calendar, email sequence, ads and the v1 research and manager steps run on `openai/gpt-oss-120b`. That spreads a run over two per-model daily quotas. Each artifact's provenance records the model that actually answered.

## ADR-036 Wave 2 and the Evaluation Lab: code-computed numbers, no invented data, dated benchmarks with baselines

- **Context.** Session 8 adds the remaining catalog agents. Many of them deal in numbers (scores, sample sizes, marketing metrics, search volumes) or in claims a model could invent (testimonials, statistics, flags). It also adds the Evaluation Lab, whose results must never be fabricated or estimated after the fact.
- **Decision.**
  - **Numbers by code.** The model rates or proposes, and code computes, as ADR-011 already requires.
  - **No invented data.**
    - Testimonials and statistics on a landing page must be placeholders.
    - Search volumes come only from a user CSV, and the contract strips any volume a model writes.
    - Performance metrics come only from user data, and the analyst refuses without it.
    - Baselines are assumptions unless code takes them from measured rates.
    - Safety flags must quote real content.
  - **Context-aware re-validation.** Each "code decides" rule takes its authority from a validation-context key that the agent always passes. Re-reading a stored artifact without that context keeps the values code set; a model can never set them.
  - **Evaluation Lab.**
    - `services/lab.py` runs a dataset through a workflow with the same deterministic checks as the critic.
    - Every report records its date, mode (simulated or live), provider and models.
    - Regressions compare only stable metrics (pass rate, calls and tokens per case, newly failing cases) with a stored baseline.
    - The datasets and offline baselines ship with the package; CI checks three of them.
    - `docs/BENCHMARKS.md` lists only real live runs.
- **Consequences.**
  - Agents with user-data inputs say plainly when the data is missing.
  - Changing a template or an agent's prompt can trip a baseline in CI. The fix is to rerun `campaign-forge bench ... --offline --save-baseline` deliberately and commit the new baseline.

## ADR-037 Public live mode: isolated settings, caps tuned to measured runs, keys in session memory only

- **Context.** Session 9 adds real model calls to the public demo. The demo must protect the owner's free quota, must never let a visitor reach the owner's other credentials, and must keep a visitor's key out of logs and storage. The Session 0 plan proposed caps of 20 calls and 20,000 tokens per live run.
- **Decision.**
  - **Two live options, both Groq** (ADR-019).
    - The owner's key is read from Streamlit secrets. It is offered only when the owner sets `CF_LIVE_OWNER_KEY` (written as the string `"true"`: Streamlit exports only string, integer and float secrets to the environment).
    - A visitor's own key is accepted only in Groq's shape (`gsk_` plus at least 20 letters or digits), so the key-pattern redaction always matches it.
  - **Isolated settings.** A live session's settings come only from values the code passes. A settings subclass with no environment, `.env` or secrets-directory source enforces this. The deployment's Groq model and sampling settings carry over; nothing else does.
  - **Caps.**
    - Per run: 25 calls, 30,000 tokens, 20 minutes, tightening the plan.
    - At once: 2 live runs per process, through one `RunSlots` shared by every browser session's `RunService`.
    - Owner key only: 3 runs per session and 5 per UTC day.
    - On the owner's key, the per-run caps hold for the whole run. The engine gives every execution a new budget, so since 2.1.4 a resumed or approved run gets only what is left. A visitor's own key spends the visitor's quota, and a resumed run there gets a new budget.
    - The per-run caps were raised from the plan because the measured `full-campaign` (19-21 calls, about 27,000 tokens) would otherwise always stop.
  - **State.** Live runs are stored in session memory, as in demo mode (ADR-008). Leaving live mode drops the live session and its key; the demo session is restored.
  - **Redaction everywhere a message is recorded.**
    - The engine redacts step errors, pause details and events with the router's secrets plus key patterns.
    - The run service redacts background errors.
    - The Lab redacts case errors, since reports may be committed.
    - The app configures the redacting log handler.
  - **Not done: OpenTelemetry** (optional in the roadmap). It would add dependencies and an exporter with nowhere free to send it. The typed event stream and per-call usage already trace every run.
- **Consequences.**
  - The flagship workflow fits a live run. A day of owner-key runs fits the free quota.
  - Counters reset on restart and a reload starts a new session, so the daily and concurrency caps, and finally the free tier, are the real bounds.
  - Enabling the owner key is an owner action in the Streamlit Cloud settings, followed by a reboot.

## ADR-038 Four owner-key live runs per day (changes one cap of ADR-037)

- **Context.** ADR-037 set five owner-key runs per UTC day, so that 5 x 30,000 tokens stay under Groq's 200,000 tokens per day. Requests did not matter then: the limit was 1,000 per day and model. Groq lowered it to 100 (read on 2026-12-22, `docs/FREE_TIER_POLICY.md`), and five runs of up to 25 calls can ask for 125.
- **Decision.** The default of `CF_LIVE_DAILY_RUNS` is 4: 4 x 25 calls is 100 requests. The other caps stay. Lowering the calls per run instead was rejected, because the measured `full-campaign` uses 19-21 calls and must fit.
- **Consequences.**
  - The planned calls and tokens of a day's owner-key runs fit the free quota again.
  - It is a plan, not a guarantee. A call that is retried after a transient failure sends more than one request (`CF_MAX_RETRIES`). Groq counts the last 24 hours, while the app counts UTC days, so runs before and after midnight add up. Four runs that all reach their cap leave nothing over.
  - If the quota does run out, a run pauses and keeps its finished steps, as before.
  - `tests/test_live.py` checks the defaults against both limits.

## ADR-039 Items over a hard limit are left out when the repair fails (extends ADR-027)

- **Context.** One Google headline of 31 characters refused a whole pack of ads. When the one repair did not shorten it, the step failed and the report lost every ad, including those within their limits. The social calendar and the repurposed content had the same rule.
- **Decision.**
  - The first answer is still refused as a whole, so the model is asked to shorten what is too long.
  - When no repair is left, the answers are validated once more, newest first. `AdPack`, `SocialCalendar` and `RepurposedContent` then keep the items that fit and list the others in `left_out`, with the reason.
  - The minimum sizes stay: 2 ads, 3 posts, 3 pieces. With fewer left, the step fails as before.
  - Only code fills `left_out`; anything a model writes there is ignored.
- **Consequences.**
  - Nothing over a hard limit is shipped. The list follows the deliverable, in the campaign report or in the artifact of a workflow without one, so the text can be shortened by hand.
  - A channel can end up without ads when all of its variants were too long; the list says so.
  - The evaluation has a non-critical check, `nothing_left_out`.
  - Email sequences are unchanged: their limits are recommendations, and a sequence with a missing email would no longer make sense.

## ADR-040 A revision starts from its draft, and the best version wins

- **Context.** A revision received the critic's notes but not the text they were about, so it was a new first draft. The last version was kept even when it scored lower: in a test, a draft with 0.50 was replaced by one with 0.00. Emails were scored without their bodies, because their Markdown left them out.
- **Decision.**
  - `to_markdown()` of every contract renders every field a model wrote. A test fills each contract with unique words and looks for all of them.
  - The engine passes the reviewed version as `previous_draft` to an agent that declares this input. All reviewable agents of the library do; plugin agents and `legacy.*` agents are unaffected.
  - The engine keeps the version with the best score, together with its own review. With equal scores the later one wins, because it has answered the notes.
  - A judge that reads several deliverables gives each a fair share of its limit, and is told where a text was cut. Before, a long first text could push the last ones out.
  - `rule_flags` runs on every content deliverable. It is advisory and costs no model call.
- **Consequences.**
  - A revision costs more prompt tokens (at most 6,000 characters of draft).
  - The prompts changed, so `prompt_version` is 2 for these agents, and a run paused before the update runs their steps again.
  - Scores of email sequences from before this change are not comparable with later ones.

## ADR-041 Campaigns are stored beside the runs, with append-only content versions

- **Context.** A run has a brief and outputs, but nothing lasts beyond it: a brief cannot be a draft, a text cannot be changed after the run, and a second run knows nothing of the first. Working on a campaign needs all three.
- **Decision.**
  - A new package `storage` (layer 2) holds campaigns, their runs, content items and content versions. `CampaignService` is the only way to them, and every query takes a `Scope`.
  - The tables are in the memory database (`CF_MEMORY_DB`). It already holds what a tenant owns, so one file is one backup, and `memory forget` deletes all of it.
  - **Versions are append-only.** Generating, editing and restoring each add one. Nothing changes or deletes an old version, short of deleting everything of the tenant.
  - **A stale change is refused.** A campaign has a `revision`, and an edit names the version it started from. If either is no longer the newest, the answer is a conflict and nothing is overwritten.
  - **The plan is a dry run.** Which steps run depends on the brief, so the service runs the workflow on the offline responder and reads the result. That takes milliseconds and is the engine's own decision, not a second copy of its rules.
  - **Outputs are taken over when the run ends, and again on every read.** A crash between the two loses nothing, because taking over twice adds nothing.
  - A version keeps a digest of the brief it was written from. A different digest marks the text as written for an older brief. A counter would mark it also when the brief was changed and changed back.
  - An edit goes through the same check as an edit at an approval gate (`orchestration/edits.py`).
- **Consequences.**
  - The engine, its checkpoints and `/api/v1` did not change. A run that a campaign started is an ordinary run.
  - The status of a campaign is only `draft` or `planned`. What a run is doing comes from the run.
  - An edited text stays marked as written for an older brief until it is generated again. The check compares briefs, not meanings.
  - A tenant can have 1,000 campaigns, and a text 500 versions.

## ADR-042 Numbered migrations with a copy of the file first

- **Context.** The memory database created its tables with `CREATE TABLE IF NOT EXISTS`. That cannot change a table that exists, and people have files with data from 2.1.
- **Decision.**
  - Migrations are numbered, and the file lists the ones it has had (`storage_migrations`). All missing ones run in one transaction: the file has the old format or the new one, never something between.
  - Before the first migration of a file with content, SQLite's own backup writes a copy next to it: `<file>.v<number>-<time>.bak`, with the number of the last migration that the copy has.
  - A file with a migration that the program does not know is refused with a message.
  - A test upgrades a file that the released 2.1.7 wrote, and another one fails in the middle and finds the old file unchanged.
- **Consequences.**
  - Going back to 2.1 works: it ignores the new tables, and an upgrade after that finds everything again. To get the exact old file, use the copy.
  - The copies are not deleted by the program. They hold the same data as the file, so they belong to what you delete when you delete your data by hand.

## ADR-043 `/api/v2` for campaigns, and browser sessions in the same gate

- **Context.** The campaign app needs an API for drafts, plans, versions and exports. `/api/v1/campaigns` means something else: it starts a run. A browser app must also not keep an API key where a script can read it.
- **Decision.**
  - Campaigns get `/api/v2`. `/api/v1` stays as it is and is not deprecated: it is the API for starting and reading runs.
  - **A browser exchanges its key for a session**: an `HttpOnly`, `SameSite=Strict` cookie for 7 days (and `Secure` over HTTPS). The database has only a hash of its token. A session ends when its key leaves `CF_API_KEYS`.
  - The key is sent in the `X-API-Key` header, not in a body, so the one gate that checks keys before any body is read also checks this one, with the same limit on wrong keys.
  - Every change that uses the cookie needs the header `X-CF-Client`. Another site cannot send it without permission, which this server never gives.
  - The cookie works only below `/api/v2`. `/api/v1` accepts keys only.
  - **The web app has a limit of its own, five times the one of a key.** One page takes about five requests. With the limit of a key, a person who opened 24 pages in a minute was shut out, with nothing but an error on the screen. The two are counted apart, so a script with the same key does not stop the browser.
  - **On your own computer there is no key.** `campaign-forge serve` listens on 127.0.0.1 and prints a link that signs in one browser, once. Its token is in the fragment of the address, which a browser does not send, so it is in no log. The session uses the same local tenant as the command line.
- **Consequences.**
  - Two versions of the API exist side by side, and both are in one schema.
  - Without `X-CF-Client`, a script that wants to use a cookie gets 403. Scripts should use a key.
  - Restarting `serve` keeps the sessions, because they are in the database.

## ADR-044 A React app for campaigns, next to the Streamlit app

- **Context.** Streamlit runs the script again on every interaction. An editor with unsaved text, versions side by side, a warning before leaving and addresses for every page work against that. The public demo, however, depends on Streamlit's free hosting.
- **Decision.**
  - The Streamlit app stays: it is the public demo, the Run Inspector and the Evaluation Lab. Campaigns get an app of their own in `web/`: React, TypeScript, Vite, React Router and TanStack Query, in plain CSS. No component library, no chart library and no state library: the platform has dialogs, and the rest is small.
  - FastAPI serves the built app from the same address as the API, so there is no CORS and one process to run. Its policy allows scripts, styles and requests of that address only.
  - The types of the API are generated from `docs/openapi.json`. The lint step fails when they are out of date.
  - The app has no rules of its own. Limits and states come from the server; what the app checks while you type, the server checks again.
  - The build is not in the repository. Whoever installs from source builds it with Node.js; without it, `serve` says so, and the API works as before.
- **Consequences.**
  - A second language and toolchain, with lint, type, component and browser tests in CI.
  - Features for runs exist in both apps for now, in a simpler form in the new one.
  - The Docker image does not contain the app yet.

## ADR-046 Gemini has default models: Flash-Lite, with another model as critic

- **Context.** Groq's free limits fell to 100 requests per day and model, about four full campaigns. Gemini was supported, but the user had to name one model for every agent, and nothing accounted for its thinking tokens. On 2026-12-29 a new free project had 500 requests per day for each Flash-Lite model and 20 for each larger Flash model.
- **Decision.**
  - Writers and the report use `gemini-3.5-flash-lite`. The critic and the other checks use `gemini-3.1-flash-lite`, so no model reviews its own text and the load is spread over two daily quotas.
  - The larger Flash models are not used by default: 20 requests a day are less than one campaign, and they were overloaded when tested. If a user pins one, the profile asks for its lowest thinking level.
  - A fallback provider without a key is skipped with a warning. Before, its missing key replaced the rate-limit error, so the run failed instead of pausing.
- **Consequences.**
  - `CF_PROVIDER=gemini` needs only `GEMINI_API_KEY`. With `CF_FALLBACK_PROVIDERS=groq`, Groq takes over when a Gemini limit is reached.
  - The public demo stays on Groq (ADR-019): Google's terms allow only paid services in an app offered to users in the EEA, Switzerland and the UK.
  - Google's free models are sometimes overloaded (HTTP 503). In three live runs on 2026-12-29 a retry solved it each time, but one short request took 63 seconds. An overload does not start a fallback: that still needs a quota or rate limit (ADR-010).
  - Model ids and limits change. `scripts/provider_smoke.py --live` asks every default model one short question.

## ADR-047 A listed fallback also answers during an outage (changes one rule of ADR-046)

- **Context.** Until now a fallback answered only after a quota or rate-limit error. Google's free models are sometimes overloaded: they answer HTTP 503, or not at all. When the retries did not help, the step failed, although a working provider was listed.
- **Decision.**
  - A provider in `CF_FALLBACK_PROVIDERS` also answers when the first one is unavailable or times out after all its retries. The other rules stay: only listed providers, and every artifact records who answered (ADR-010).
  - If the first provider is down and the backup is at a limit, the run pauses with the backup's limit as the reason. An outage alone still fails the step.
  - A refused key or a rejected request starts no fallback, because it needs a correction by a person.
- **Consequences.**
  - Every call tries the first provider again, so a long outage makes a run slow. Measured on 2026-12-29 with a local server that always answers HTTP 503 and Groq as the backup: 19 seconds per call with the default 4 retries, 73 seconds with 6. Calls that time out take longer: by calculation about 5 minutes with the defaults. Fewer retries or a shorter `CF_REQUEST_TIMEOUT` reach the backup sooner.
  - Without a listed fallback nothing changes.

## ADR-048 A fact sheet for each campaign, compared with its texts by code

- **Context.** A model writes prices, percentages and dates that nobody gave it, and a real price changes after the texts are written. Both errors look like correct text, so a person who reads quickly misses them. A model that checks the texts would cost calls and make errors of its own.
- **Decision.**
  - A campaign has a **fact sheet**: lines with a name, a kind (price, percentage, rating, date, number, or an approved claim), a value and a source. Only a person writes it. A line has a `revision`, so a change that started from an older state is refused.
  - **Figures in the brief count too**, and so do the campaign dates. Code reads them from the product name, the description and the audience whenever they are needed; nothing is stored twice. The goal is left out, because "sell 500 bottles" is not a fact yet. A newer value for one of them is a fact that replaces it.
  - **Code compares, no model.** `evaluation/figures.py` reads the figures of a text as values, so `EUR 29`, `29,00 EUR` and "29 euros" are the same. A figure that nothing backs gets a note at its field. It looks at prices, percentages, ratings, dates and large counts. "3 reasons" and "24/7" stay silent, because a note that is wrong too often is soon ignored.
  - It compares **values, not meaning**. With "20%" on the sheet, every "20%" is backed, also a wrong one.
  - A person can mark a figure as right in one text. The mark is kept and can be taken back.
  - **A changed fact keeps its former values.** Texts that still have one are listed, and "replace" writes the new value in the notation of the text, as a new version (`corrected`). It changes one text at a time from the version that was read, so a text that somebody edited meanwhile gives a conflict of its own. The result is read again. If it does not say the new value, nothing is replaced and the place is left to the person.
  - **No agent reads the fact sheet or the campaign dates.** They check texts, they do not write them. A run knows a price only from the brief, so the rules of ADR-051 hold without an exception: a changed fact alone makes no step run again, and the texts that still have the old value are listed.
  - **The brief is corrected in the same way as a text.** A new run would bring the old price back from there into every text. So the brief is listed with the texts, and "replace" changes it like any other change of a brief: with its revision, its limits and its entry in the log. Only the fields whose figures count are looked at, so a goal stays as it is.
  - **After that, the texts that depend on the changed field answer an older brief, also those that have the new value.** Code can tell that no older value is left in a text. It cannot tell that the text fits the changed brief. Approving it again says so, and a text that was corrected needs a new approval anyway. A second rule for "outdated" would have to be explained and would be wrong at times.
  - The check was **measured before it was shown**, and a test holds the result ([BENCHMARKS.md](BENCHMARKS.md#checks-by-code)).
- **Consequences.**
  - Everything here is advice. No note blocks a save, an approval or a launch.
  - A note on a figure can be marked as right in a text, but not in the brief. If the brief says "35 EUR instead of 29 EUR", it stays in the list.
  - Numbers written as words and small numbers with a unit ("48 hours") are not found. The benchmark counts these misses.
  - The rules know the currencies, months and separators of English, German, French, Spanish and Italian. Others are read only in part.

## ADR-049 Approved versions, campaign dates, a launch check and an activity log

- **Context.** What embarrasses in a launch is small: a text that nobody read, a price that differs between two texts, a `[City]` that nobody filled in, an email after the last day. Code can find these. It needs to know which version a person approved and when the campaign runs.
- **Decision.**
  - **An approval belongs to one version** of a text. A new version is not approved, wherever it comes from. It keeps the digest of the brief and the brand, so approving a text again after one of them changed also says that the text still fits.
  - A text is a `draft` or `approved`. There is no `in_review`: one person works on a campaign, and nothing would read that state. The plan and the visual concepts need no approval, because nobody publishes them.
  - A campaign gets a first and a last day, both optional, and the statuses `active` and `completed`. A planned campaign can go live, an active one can be completed or set back to planned, and a completed one can go live again. A status locks nothing.
  - **The launch check** (`evaluation/launch.py`) has eight rules: every text approved, not out of date, without gaps, within the lengths that people see, one price, a source for every other figure, a link in every email if one has it, and everything inside the campaign dates. A campaign with a brand has one more (ADR-055). Every finding names the text and the field. A rule that cannot be checked says why and does not count as passed. The lengths are those of the forms (`services/limits.py`, ADR-050). A long caption of a post is no open point: a feed folds it, people open it, and the writer is asked for up to 220 characters where the first 125 show.
  - **It blocks nothing.** Going live with open points needs a reason, and names the check that the person read. If the check says something else by then, the answer is a conflict.
  - **Merge fields are allowed once for the whole campaign.** `{first_name}` or `[City]` can be there for the tool that sends the text. A person says so once; after that they are silent in every text. "TBD", "lorem ipsum" and `example.com` can never be allowed.
  - **An activity log** keeps what really happened: campaign created, brief changed, run started and stopped, text edited, restored, corrected or approved, fact changed, status changed with its reason. A trigger in the database refuses to change an entry. Brief changes within ten minutes are one entry, because the brief saves itself.
- **Consequences.**
  - "Active" is what a person decided. Campaign Forge publishes nothing and does not know what is online.
  - A campaign from before this version has a log that starts now.
  - `memory forget` and the deletion of a campaign (ADR-054) delete facts, approvals, marks and the log. Apart from that, only the entry of a run that could not start is taken out: it did not happen.

## ADR-050 One form for every text, with its limits and notes from the server

- **Context.** Only emails had an editor in the campaign app. There are ten kinds of texts, with lists in lists, limits that depend on the platform of an ad, and values that code computes. Ten separate editors would each repeat the drafts, the conflicts, the focus and the limits. A form drawn from the JSON Schema would need none of them, but it reads like a table of a database.
- **Decision.**
  - **One form, described per kind.** `web/src/lib/forms.ts` has the fields of each kind: their names for people, their order, and what stands together. It has no rules. Tests compare it with the contracts, so a field that is new in a contract and missing in its form fails a test.
  - **The limits are read from the contract** (`services/limits.py`) and sent with the text: `fields` by path, and `cases` for lengths that depend on another field, with the names that a platform is known by. The app follows them while someone types. The server checks every save again.
  - **A draft is checked by the server.** `POST .../check` returns the notes and the problems of a text that is not saved. It calls no model and stores nothing. The app asks after a pause of 0.6 seconds and throws old answers away. A second copy of the claim rules in TypeScript would have been faster to answer, and wrong after the next change of a rule.
  - **Nothing moves under the hands of the person who types.** Every field keeps a free line for its count, its problem or its first note. When something appears above the field with the focus, the page scrolls by the same distance.
  - **Order.** Emails and posts are sorted by their day on the server, so they have no buttons to move them. After a save, the focus follows an item to its new place.
  - **What code computes is read only**: the share of a channel, and what was left out. The rest, such as warnings, goes back to the server as it came and is computed there.
  - **A preview is there only if it shows something that the form does not:** where a text is cut off, what an ad on this platform leaves out, what people see without a preview text, and where the posts of a thread begin. It has no logo, no name, no picture and no likes, and it does not copy how a platform looks.
  - **A person may write real proof.** The rule that a quote or a figure on a landing page stays a placeholder holds for the answers of a model only.
- **Consequences.**
  - The limits of the platforms are the commonly documented ones (ADR-027). Where a feed folds a caption is taken from the same table as the text of an ad. The real place depends on the device.
  - A new kind of text needs its fields in `forms.ts`. Until then it can be read, compared and restored.
  - A draft that is edited for long costs about one small request per pause. They count for the limit of requests per minute. If it is reached, the app says that the notes are not up to date, and saving still works.

## ADR-051 A new run of a campaign takes over the steps that still hold

- **Context.** Every run of a campaign started from nothing. A full campaign is 14 model calls, and a free Groq project has 100 a day per model. A new email, a new tone and another channel all cost the same 14 calls, although most of the work before them did not depend on the change. The engine could already tell for a resume whether a finished step still holds, but by the ids of its inputs, which are new in every run, and with the whole brief as input of every agent.
- **Decision.**
  - **A fingerprint is about content.** It covers the agent and its critic (id, version and prompt version), the review settings, and what the inputs say: their data, claims and evidence. Ids, times and token counts are not in it.
  - **An agent declares which fields of the brief it reads** (`InputSpec.fields`), and the engine passes it no others. A field that is read without being declared raises an error and fails the step, so a wrong declaration cannot show an old text as current. An agent that declares nothing gets the whole brief, and every change of the brief then counts; this is so for plugins and for the 1.x agents. A test lists, for every agent, the fields it leaves out on purpose, so a new field of the brief needs a decision for each agent.
  - A critic that declares its fields sees of them only those that the writer had. Otherwise another channel would make the critic, and with it the text, run again, and a writer would be judged on something it was never told. The critic's question about the tone is left out when the writer had no tone.
  - **A new run needs more than a resume.** It also compares provider, model, temperature, answer length and research tools (`reuse_key`), for the agent and its critic: a person who changes the model wants to see what the new one writes. The critic counts with the model that really judges, which is not the writer's where the provider has another (ADR-059). So nothing simulated is taken into a real run. A resume does not compare them: after an exhausted quota, another provider is the usual way to go on, and finished steps must not be paid for twice.
  - **What is taken over is decided before the first step**, and a step after one that runs always runs. If its new input came out the same by chance, that call is wasted. In return the plan and the run make the same decision, and the number of calls that a person approves is the number that is used.
  - **Which critic asks is in the key, how the provider checks the form is not.** Another critic, or the same one with another prompt, can send back what the first lets pass. `CF_STRICT_SCHEMA` (ADR-060) changes how an answer gets its form, not what it must meet: the same contract checks it either way, and again when it is taken over. A provider can also refuse a schema in one call and not in the next, so the key could not say what really happened.
  - A result is not taken over if parts of it had to be left out (ADR-039), unless a person has edited it since; if a fallback answered it with simulated text; or if it no longer meets the contract of its kind. A review score below the threshold does not count against it: the step was accepted, and "write again" is one click. The same goes for a text whose review failed (ADR-059). Its step says "not reviewed" in every run that takes it over. Writing it again by itself would also repeat every step after it, in each new run for as long as the critic fails.
  - The record of the new run holds the results it took over, each with the run that made it. It stands alone when the earlier run is deleted. Calls and tokens count only what this run used.
  - **Later steps read a text as people left it.** Somebody who corrects a price in the core copy does not want the old price in the next ads. The consequence is honest and visible: after an edit, the plan shows that the texts made from it would be written again.
  - Going back to an earlier brief brings back its texts, with the edits people made of them, as new versions and without a model call. For this a campaign looks at its last 10 runs.
  - One text can be written again. Then only its step runs, and before it only what no longer holds. The others are taken over or left out, so a new email costs one call.
  - A text is marked as outdated only if the brief changed in a field that it depends on, through all steps before it. Before, any change of the brief marked every text, also those that the plan would keep.
  - **Runs saved before this change keep the old fingerprint for their whole life** (`fingerprint_format` 1), and resume with it. A record written by the code before this change is a test case. Their steps are not taken into new runs, because nothing says with which model they were made.
- **Consequences.**
  - Measured with the offline demo on a full campaign of 14 calls: another tone 8, other channels 6, one email 1, nothing changed 0. Product, audience or goal: all 14, because the research depends on them.
  - In every interface, the research, positioning and SEO agents no longer see the tone and the channels, the strategists and the experiment designer no longer see the tone, and the writers no longer see the channels, except those of ads, social posts and visuals. Their prompts are shorter by those lines, so their `prompt_version` is raised. It is also part of the old fingerprint, and a paused run would have paid again for research that is as good as before. A list (`SAME_WORK_AS`) names the eight prompts that lost only these lines, so such a run keeps their results. An entry is of no use once its prompt changes again, and a test asks for its removal then.
  - Raising `prompt_version` when a prompt changes is now more than a note in the artifact: without it, a campaign keeps the text of the old prompt until somebody asks for everything again.
  - `/api/v1`, the command line and the Streamlit app start every run from nothing, as before.

## ADR-052 A run is followed with a light request, and a file lock says who executes it

- **Context.** While a run executes, the campaign app read the whole campaign every 1.5 seconds: the brief and every text, to learn that nothing had changed. The plan was to replace this with server-sent events (SSE). A second problem came up on the way: another process on the same data, such as a second server, saw a run that was going on as "interrupted" and offered to resume it, which would have paid for its steps twice.
- **Decision.**
  - `GET /api/v2/campaigns/{id}/run` answers with the last run alone: its status, its steps, and the names of the finished texts. The app asks every 2 seconds, and only while a run executes and the page is visible. It reads the campaign again when one more text is finished or the run has stopped.
  - **No event stream.** A stream would show a finished text about 1 second earlier, in a run whose steps take several seconds each. For that it would need a limit on open streams, a heartbeat, a bridge from the threads of the engine to the server, a way to send again what was missed, and this same endpoint: as the fallback, after a restart, and for a run of another process, whose events do not arrive here. The answer of the endpoint is always the whole state from the store, so none of these cases needs code of its own. A reason to look again would be texts that appear word by word.
  - **The process that executes a run holds a lock on a file** (`<memory database>.running/<run id>.lock`). The operating system ends the lock with the process, however it ends. So a run whose record says "running" and whose lock is free was interrupted, and this is known at once: no heartbeat that has to be written, no waiting for a time limit. A resume takes the lock first, so two processes cannot execute the same run.
- **Consequences.**
  - Measured with a full campaign of 14 calls, 6 texts and 6 seconds per answer (a run of 54 seconds), with the old way of asking in brackets: 63 kB (95 kB), 229 SQL statements (424) and 38 requests (41) a minute. The answer is 1.5 kB instead of 3.2 kB. The limit is 120 requests a minute for each key.
  - A finished text appears after 1 second on average and 2 at most, plus one request. Before, it was 0.75 and 1.5.
  - With very fast answers most requests find a new text, and the two ways cost about the same.
  - Only the process that executes a run can cancel it. The others answer 409 and say so.
  - The folder of the locks is empty while nothing runs. After a crash, one empty file stays there until its run is resumed. It must not be on a file system without locks, but SQLite has the same condition.
  - `/api/v1` uses the same locks. The Streamlit app does not, because each of its sessions has its own runs.

## ADR-053 Custom workflows are stored, and checked again when they are read

- **Context.** Custom workflows lived in the memory of the process: a restart lost them (ADR-034). `/api/v2` has a database now.
- **Decision.**
  - They are in the table `custom_workflows` of the memory database, by tenant and id, as the JSON that was checked. Configured secrets are removed from it, as everywhere.
  - **A definition is checked again each time it is read.** Whether it is valid depends on the agents that are installed and enabled today. One that is not valid is left out of the list, and `X-Invalid-Workflows` has its id, in the same way as damaged runs are reported. It stays stored, so it is back when the missing plugin is back.
  - A built-in workflow of a later version can get an id that somebody uses. The built-in one then wins, and theirs is reported as not valid.
  - `DELETE /api/v1/workflows/{id}` is new. Before, a restart was the only way to get below the limit of 50, and now nothing would be.
- **Consequences.**
  - `memory forget` deletes the workflows of the local user too, and says how many. A test looks into every table that has an owner, so a table that is added later cannot be forgotten.
  - A run keeps its own copy of its definition, so it can go on after its workflow was changed or deleted.

## ADR-054 Managing campaigns: pages that miss nothing, copies, an archive, and one place for deletion

- **Context.** The campaign table showed every campaign in one order. With more than a page of them you need to search, filter and sort, and a campaign must not be missed because it changed while you were reading. Campaigns also could not be copied, put away or deleted. Several parts of the program store something for a campaign, so a deletion can easily forget a table.
- **Decision.**
  - **The server searches, filters and sorts.** A page starts after the last campaign of the page before (its sort value and its id), not at a number. A page also says up to which change it was read; the next page begins with the campaigns that changed since and are now before its start. So every campaign comes at least once, and the later copy is the right one. The times of two changes in one process are never equal, also on a clock that stands still for 15 ms.
  - **A copy shares no row with its source.** It is a new draft with every setting and, if you want, the newest text of each kind as version 1 with a note of where it comes from. The facts are copied too: without them, every price in the copied texts would be a figure without a source. The first and the last day are not, because a copy is mostly for another time, and the launch check asks for them. The targets and the imported results stay behind for the same reason: a target from the last time would give a verdict that nobody asked for. So does the list of what went to the webhook, because nobody has sent the copy. The landing page comes along, because it belongs to the product like the brief, and the app shows it above the links that are made with it. Approvals, marked notes and the log stay with the source, because a person decided them about other texts; the log of the copy begins with the name of the campaign it comes from. The conversation with the assistant, its proposals, and options that wait for a decision stay too, because they are about the texts of the source. A copied text is outdated only if it was outdated in the source. It has no run, so deleting the source takes nothing from it. For the same reason its first run takes nothing over (ADR-051) and costs the full number of calls, which its plan shows. A copied text can be edited at once, but it cannot be changed on request (ADR-061) before it was generated in the copy: its writer needs what it knew, and that is in the run of the source.
  - **The archive only hides.** The campaign keeps working and its revision does not change; its log notes both ways. Its approved texts can still go to the webhook (ADR-064), also one that waits for its next attempt: a person asks for every delivery, and archiving says nothing about whether a text is right. To stop a delivery, take the approval back. If the archive blocked sending, it would be a second status that nobody sees. What needs you now (waiting, paused and failed runs, outdated texts) leaves archived campaigns out. An active or completed campaign is named only for a run that waits: whoever took it live has decided about its texts and about a run that failed (ADR-049).
  - **Deleting is complete.** With the campaign go its texts, every version, its imported results, its conversation with the assistant, what still waits for the webhook, and the records of its runs with their entries in the history. The text leaves the database file at once (ADR-066). The runs contain the brief and the texts, so keeping them would keep what the person wanted gone. The question before it says how much that is.
  - **Every table is registered in `storage/ownership.py`.** A test compares the list with the database and fails for a table that has a `campaign_id`, an `item_id` or a tenant and is not in it. The same list is used by `memory forget`.
  - The runs are deleted first and the campaign last. If the program stops in between, the campaign is still there and can be deleted again; the other way round, the records would stay without anyone noticing.
  - A deletion is refused while a run is executing, also in another process (ADR-052). It holds the lock of each run while it deletes the record, so nobody can resume it meanwhile, and the file that a crash left behind goes too. A paused, failed or interrupted run does not stop it, and neither does the assistant while it answers: its answer is dropped.
  - A run takes results over only from runs of its own campaign, so no other campaign loses anything.
- **Consequences.**
  - A page can have more than its limit. A client puts the campaigns together by id.
  - There is no undo for a deletion. The archive is the way to put something away.

## ADR-055 Brands and audiences for campaigns: one brand store, a check rule by rule, audiences as a copy

- **Context.** Brand profiles existed for the engine, the command line and the Streamlit app, but a campaign could not use one. The brand check gave one score and one yes or no, so nobody could see which rule was broken. The audience of a brief had to be typed again for each campaign.
- **Decision.**
  - **The brand store stays the only one.** The API uses `memory/`, with new methods that find a brand by its key, so that a renamed brand keeps its campaigns. A save names the content it started from and gets a conflict if that has changed.
  - **A campaign names its brand and does not copy it.** Whoever changes a banned term wants it to count everywhere. The digest that a text version keeps of its brief now also has the digest of its brand, and the answer says which of the two has changed. Versions from before have only the brief in it and stay as they are.
  - **A text is outdated exactly when a new run would write it again because of a setting**, and nobody has approved it for the settings of now (ADR-049). An approval keeps the digest of brief and brand, like a run does, and the webhook (ADR-064) sends no text that was approved for an older brand. The brief counts by the fields that the steps before the text read (ADR-051). The brand counts as a whole, and only for a text whose steps read it: the marketing plan does not. The brand is an input of the run, so a changed brand runs those steps again, and going back to the earlier one brings its texts back without a call.
  - **A deleted brand is said, not replaced.** The campaign keeps the key, shows that the brand is gone, and makes no plan until the person chooses another brand or none. Generating without the brand would be a silent change. The same holds for a change on request.
  - **A change on request and options (ADR-061) follow the brand as it is now**, not the one of the run that wrote the text. Otherwise a new banned term would come back with the next small change. The text stays outdated after it: one new email does not make the others follow the new brand.
  - **The plan runs with the brand, but without its words.** The dry run behind the plan has simulated texts, and a banned or required phrase in them would add a repair to the count of model calls. The voice and the steps of the brand are counted. What is taken over is decided before that, with the complete brand.
  - **Two kinds of rules, two kinds of answers.** Code decides about banned words, words to use and required sentences. It does so for the newest texts at every request, so this result is never old and costs nothing. Only a model can judge the voice and the "always" and "never" rules. It judges each rule, with a reason in English whatever the language of the texts is (ADR-058), in one call that the person starts; the answer names the texts and says what has changed since. The offline demo cannot judge, so its answer has no score and every rule is "not judged".
  - **The launch check has a rule for the brand**, if the campaign has one: the words and the required sentences, found by the same code. Without it, the check could say that nothing is open while a legal notice is missing.
  - **Required sentences are part of the profile**, each with the kinds of texts that need it. Only a person adds them: a model that writes a profile is not asked for any, and one that it writes anyway is dropped. They are looked for word for word; line breaks, capitals, the form of quotes and the last full stop do not matter.
  - **A brand draft from a website is only a draft.** `SafeFetcher` reads one page, and its text goes into one prompt as framed data. The answer must be a brand profile; anything else is refused. It fills the form, and only the person who reads it can save it. So a page with instructions in it can change the words of a draft and nothing else.
  - **A campaign copies the text of an audience** and notes which audience it was, in which revision. A brief is what the person approves; it must not change because someone edits a list elsewhere. The brief says when the audience has changed since, and takes the new text with one click. A brand is different: it is a set of rules, not a part of the brief.
  - **Only personas can have a model as their author**, because nothing else in an audience is ever suggested. The server decides it by comparison: a persona that is still as it was suggested keeps the label, a changed one was written by a person. A client cannot set it.
- **Consequences.**
  - A brand that changes between the plan and the approval counts in its new form: the revision of a campaign does not include the content of its brand. The approval is refused only if the number of calls is another one now.
  - The brand check of a workflow is stricter: it also fails for a missing sentence and for a rule that the model calls broken.
  - The audience of a brief can have 2,000 characters instead of 500, also in `/api/v1`, because it can hold criteria and personas.
  - A brand check and a brand draft are runs of their own. They count against the limits like every run, and the campaign history leaves them out.
  - The server now reads an address that a user gives it. It says nothing about why an address was refused, and a slow page ends after 30 seconds.

## ADR-056 Results come only from files that the user imports

- **Context.** A marketer wants to know what a campaign did. Campaign Forge has no access to ad accounts, and a tool that writes with a model must not give the impression that it knows results. The reader for performance files and its statistics existed, but only for one model step with one file, without days.
- **Decision.**
  - A number on the Results page was in an imported file, or code computes it from such numbers. There is no estimate, no benchmark and no forecast. No model reads the file.
  - An import is a CSV file with one row for each day and channel. The reader is the existing one, extended with a day, a text and a reason for each row that it leaves out. A preview shows how the file was read. Only the second step saves it.
  - **What is missing stays missing.** A measure that a row does not have, or a division by zero, is empty and never 0. So a sum is empty too if one of its rows does not have the measure. A file has to say 0 where there was none.
  - **A part of a sum can still decide a target.** Impressions, clicks, conversions, spend and revenue are never below 0, because the import leaves such rows out. So what the rows with the number add up to is a lower limit. If it is above a ceiling already, the target is missed; if it reaches a goal already, the target is reached, whatever the other channels did. The page says "At least", names the channels without the number, and never shows this sum as the total.
  - **Rates and costs per click or conversion get no such verdict.** The other channels add clicks too, so the value of some channels is no limit for all. A limit exists in one case only: when every row has its clicks and only a spend is missing. It is rare, and a second rule would be harder to explain on the page than it helps, so it is left out.
  - **A day with rows from fewer channels than others is marked.** Otherwise a report that ends a day earlier looks like a collapse. No gap is filled.
  - **A date that can be read in two ways** (03/04/2026) is not guessed. If the file does not settle it, the API answers 422 `ambiguous_dates` and the user chooses.
  - **Nothing counts twice.** The same rows again are refused. If two imports have the same day and channel, the newer one counts. This is worked out when the page is read, so deleting the newer import brings the older rows back.
  - **Rows find their text through a tag** in `utm_content`: `ads-2-v3` is the second ad of the ads, in version 3. Code builds the links. The other utm tags hold the channel, the kind of channel and the name of the campaign.
  - **Two texts are compared only when there is enough data.** The size is the one of a test that starts from the first text's measured rate, with 5% false alarms and 80% power. Below it, the answer is "not enough data yet" and the counts. Above it, a two-proportion z-test decides.
- **Consequences.**
  - The page is as current as the last import. A report that adds up a whole month cannot be used, because it has no days.
  - Two reports of the same days for the same channel cannot be added up in two imports. They have to be one file.
  - The two texts were usually not shown to the same people at random, so a difference is not proof that the text caused it. The page says so.
  - The test counts every impression as independent. One person can see an ad several times, so the real uncertainty is somewhat larger than the numbers say.
  - One import can have 20,000 rows, a campaign 50 imports. On the development computer the page read 200,000 rows in under a second.
  - Migration 5 adds three tables. Money has no currency: the page says that it is the one of the file.
  - An import and a deleted import are in the activity log (ADR-049), each with the name of the file. The name stays there after the numbers are gone.

## ADR-057 Files for other tools, and what they say about their origin

- **Context.** Texts leave Campaign Forge for ad managers, planning tools, calendars and mail tools. Since 2 August 2026 the transparency rules of Article 50 of the EU AI Act apply. It was open whether they ask for something on exported marketing text.
- **What the sources say** (read on 2026-12-29):
  - *Marking by the provider, Article 50(2).* Who offers an AI system that writes text has to mark its output in a machine-readable way, as far as this is technically possible. The Commission's guidelines count open-source systems too, and allow a provider to rely on the marking of the model it uses. Systems that were on the market before 2 August 2026 got time until 2 December 2026.
  - *A visible label, Article 50(4).* For text, it is a duty only if the text is published to inform the public on matters of public interest, and nobody reviewed it and takes editorial responsibility for it. The guidelines (point 131) name text in an advertisement or a product description as outside this, but not its claims about health, consumer safety or sustainability.
  - *How to mark text.* The Code of Practice, which is voluntary, says that plain text cannot carry metadata. For it the code expects a watermark that the model puts in, except in very short texts. For documents such as HTML it expects signed metadata and a watermark.
  - Sources: [Commission guidelines C/2026/6005](https://eur-lex.europa.eu/eli/C/2026/6005), [the Commission's questions and answers on Article 50](https://digital-strategy.ec.europa.eu/en/faqs/transparency-obligations-under-article-50-ai-act), [Code of Practice on transparency of AI-generated content](https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content). The text of the code was read in a copy on another site, and nobody with legal training checked this summary.
- **Decision.**
  - **Every export says who wrote the text**, where its format has a place for it: AI with the name of the model, or AI and a person who edited it. In the files for other tools these are columns in the CSV files, properties in the calendar, and `emails.json` and `meta` elements for the emails. The full export has a line in Markdown, fields in JSON and `meta` elements in HTML. Next to it is the term of the IPTC vocabulary for digital sources, which other programs can read.
  - **A run does not change the origin of a text it did not write.** A text that is taken over from an earlier run (ADR-051) stays the version it was. One that a run brings back is a new version, and the files name the version it was restored from and the day the text was written, not the day it came back.
  - **Every export says whether a text is approved** (ADR-049): the CSV files in a column, the full export under each text, and `emails.json` and the JSON export in `review`. In the calendar the title of an entry begins with "Not approved:", because people see nothing else of it on the day. Nothing is held back: a draft often goes to a colleague to be read.
  - **The text itself stays as it is.** No label is written into an ad, a post or an email. If one is needed, for example for an article on a matter of public interest or for a claim about health, safety or sustainability, the person who publishes decides.
  - The origin is not signed, and there is no watermark. The program runs on the user's own computer, so a key in it would prove nothing, and the text comes from models whose sampling it does not control. Whoever wants to remove the origin can.
  - The app and the documents do not say that an export complies with a law. This is a product decision and not legal advice. If Campaign Forge is offered as a service, its operator has to check these duties again.
  - **Ads and the social calendar are CSV, the calendar is iCalendar, the emails are a ZIP** with HTML and text. All are made on request from the newest versions and are not stored.
  - **A cell that a spreadsheet would run as a formula gets a `'` in front.** Taking one away gives the text back. The hashtags and handles of posts begin with such characters, so removing or refusing them would damage real texts.
  - Calendar entries are whole days without a time zone. An entry keeps its id over all versions, so a second import updates it instead of adding another one. A calendar program does that only if the number of the entry (`SEQUENCE`) went up. The number is therefore the minute of the campaign's last change and not the version of the text: moving the first day, an approval and a new landing page change the entries too.
- **Consequences.**
  - A program that reads the CSV files has to take the `'` away.
  - The columns are separated by commas. Excel with Italian or German settings expects semicolons, so there the file has to be opened with "From Text/CSV".
  - The calendar file needs the first day of the campaign. Without it the calendar shows "Day 1", "Day 4" with a link to the place where the dates are entered, and the file is refused with a reason.
  - The guidelines and the code are new and can change. The place to change is `domain/origin.py`.

## ADR-058 Optional fields in the brief, a language for the texts, and claim rules by language

- **Context.** The brief had no place for a budget, a duration, key messages, things that must not be said, or a language. Every word rule for risky claims was English: four risky claims in Italian gave no note, and "save 40%", "climate neutral" and "only 2 left" gave none in English either. EU rules now ask for proof of exactly such claims.
- **Decision: the fields.**
  - Six optional fields: objective, budget with currency, duration in weeks, key messages, exclusions, language. A brief without them gives every agent the same text as before, byte by byte. For that reason no `prompt_version` was raised: the same input gives the same prompt, and a higher number would only make paused runs repeat finished steps. The digests of the prompts show it: they have a scenario with the new fields, and all other digests stayed.
  - Each agent declares the fields it reads, as for the rest of the brief (ADR-051). The engine passes no other field, and a changed field runs again exactly the steps that read it: another budget only the plan and the report, another language every text but not the plan. `agents/brief_rules.py` turns the fields into rules for the writers.
  - A plan is asked to divide a budget only if there is one. It then has a contract of its own (`BudgetedPlan`), so a schema that a provider enforces never asks for a number without a use.
  - Code does what code can do. It divides the budget by weights that the model gives, makes the phases fill the duration, keeps posts and emails inside it, and looks for excluded words in every text: such a text is written again once, then refused or left out. A person may still save it, and then there is a note. Key messages are asked for, and the app shows where one stands word for word. The critic is asked three questions more, one each for the language, the key messages and the exclusions, but only about fields that the brief fills and the writer had. Any "no" sends the text back. It judges paraphrases, which code cannot.
- **Decision: the language.**
  - A language is a tag such as `it` or `pt-BR`, from a list of 52 languages with any region. Free text could carry an instruction into the prompt, and a short list would exclude most users.
  - What people publish is in that language: copy, ads, posts, emails, pages, keywords, and the brand terms that go into them. Research, positioning, the plan, reviews, image prompts, and every heading and date that code writes stay English. They are for the team, like the interface, and the image models understand English best.
  - Four fields inside a text are for the team too: the purpose of an email, the idea for a picture, the name of a sequence, and what a piece was made from (`FOR_THE_TEAM`). The writer is told to keep them in English, no check calls that a wrong language, and a key message there does not count. What must not be said holds for them as well, because an idea for a picture ends up in a post.
  - Code recognises English and Italian by their common words. It fails the check of a text that is clearly in the wrong one of them, because answering in English is the usual mistake. It says nothing when it is not sure.
- **Decision: the claim rules.**
  - One list per language, chosen by the language of the brief; without one, by the text itself. There are new rules for price reductions, time and stock, customers and ratings, and generic green claims ([CLAIM_RULES.md](CLAIM_RULES.md) with the sources).
  - For a language without rules the app says so at every text, in the notes of the step, in the report and in the safety review. It never shows an empty list as good news. The deterministic check `risky_claims` has no result there, because "passed" would be untrue and a writer cannot repair it.
  - The Italian list is switched off by the constant `READ_BY_A_SPEAKER` until a person has read [the sheet](ITALIAN_CLAIM_RULES.md). It is a constant and not a setting: what was read is this list in this version, not an installation.
  - The notes say what to check. They never say "legal" or "illegal".
- **Decision: next to the fact sheet and the dates (ADR-048, ADR-049).**
  - Figures in a key message back a text, as those in the product description do. The texts are asked to say it word for word, so "20% off" there is no unknown figure. A changed fact is put into a key message too.
  - An approved claim silences the claim rules for its words, in every language. A note from the brief stays: a claim can be true, and this campaign may still not want to say it. No note about a claim, an excluded phrase or a language can be marked as right. If its figure is marked, the note about the claim stays.
  - A key message backs an absolute property such as "BPA-free" too. The words of that list are English. In a text in another language only those that such texts use as well are noted, and "100%" with a word behind it is not: "100% cotone" would look unknown next to a brief that says "100% cotton". If no text is in English, the launch check says that it did not check the words.
  - The duration is for the texts, and the first and the last day are for the check before the launch. If they differ by a week or more, the brief and the form of the dates say so (`duration_problem`). Nothing is corrected, because only a person knows which one is wrong.
- **Decision: next to changes on request, options and the assistant (ADR-061, ADR-062).**
  - The language of the brief is the one of the texts, whatever language a request is in. A changed text and new options are in it. The rules of the writer say so already, and the request says it once more at its end, because the last words before it can be in another language. The assistant answers in the language of the question. Its prompt says that these are two things.
  - One new part does not translate the rest. If the brief asks for another language by now, the part is in the new one, and the text keeps the tag of the old one and stays outdated. The whole text written again gets the new tag.
  - A part that is written again, and every option, is held to the exclusions, like to the banned terms. Only the part is: words that a person left somewhere else in the text do not stop a change. The duration does not refuse a part, because a person may have moved an email past the end on purpose. It is in the task of the writer.
  - The assistant can propose all six fields, and can propose to empty one. It reads a list and a budget as the JSON that it may write, and an empty field as "(empty)". The user sees them in words, such as "EUR 5,000" and "Italian". The brief still has 1,000 tokens in its prompt. An example with all six fields needs about 170, one with five key messages and ten exclusions about 280. One that is too long loses the end of its longest field and no other line, so that the language is never what is missing.
- **Decision: which channels a writer gets.**
  - The writers of posts and of ads got every channel of the brief, and the model had to choose. In a live run three of five posts were emails and search ads, and two of six ads were emails, in a campaign that has emails of its own. Now code decides from the name (`agents/channels.py`): posts are for social networks, ads for places that sell them, and email is for neither. "Facebook ads" gets no posts, and "facebook group" gets no ads.
  - Channels are free words, so some names say nothing, such as "webinar". Such a name is used only if the brief has no better one, because a post "on webinar" is no use to anyone. If there is no name at all for a writer, as with "email" alone, its texts are for "social media" or "online ads" and not for a platform that nobody named.
  - The contract holds the model to its channels. A text for another one is asked for again once and then left out by name, like an ad over its limit. "Instagram Reels" counts as "instagram". The rule is only for what a writer writes from the brief. A person can edit an old post for "email", have it changed, or write one for any channel. The editor offers the channels that fit and takes any other name.
  - Nothing is dropped without a word. A note of the step names what the writer did not get, and the plan says before the run which channels get no text (`channel_note`). It also covers types without an email sequence.
  - A plan with a budget has two numbers for each channel. The first is the share of the work and the second is money, so email can have 26% and EUR 0. Both stay, because work without a budget is real, and a sentence below the table says so.
- **Consequences.**
  - The rules find words. On sentences written after them they found between a quarter and a half at the first try ([CLAIM_RULES.md](CLAIM_RULES.md)), so they do not replace a reader.
  - One live comparison was made: the same email campaign once with the field and once with "Write every text in Italian" in the tone, on 2026-12-29 with `gemini-3.5-flash-lite`, one run each ([BENCHMARKS.md](BENCHMARKS.md#the-language-of-the-brief)). Everything that would be published was Italian in both. What the field added is the key message in all three emails instead of one. Nobody has judged which Italian is better, and one run each is no proof of a rate.
  - Code knows 17 social networks and two search engines by their names in Latin letters. Another one is unknown until its name has "social" or "ads" in it, and the plan says so.
  - The offline demo writes only English. For another language it marks its texts, such as "EcoSip (German text)", and does not pretend.
  - The form of the Streamlit app does not offer the new fields. A JSON brief with them works there and in the CLI.
- **Switched on (2026-12-29).** Someone who speaks Italian well has read the sheet and found the rules right. `READ_BY_A_SPEAKER` is `True`, and Italian texts get the same notes and checks as English ones.

## ADR-059 The critic is another model than the writer, and answers yes/no questions

- **Context, the judge.** A model rates its own text too high. ADR-046 gave Gemini a model of its own for the critic. At Groq the core copy was still written and judged by `qwen/qwen3.8-27b`; only long texts, which `openai/gpt-oss-120b` writes, had another judge. After a fallback in the middle of a run the same could happen to a Gemini user.
- **Context, the score.** A score from 1 to 5 for "clarity" or "memorability" is a matter of taste. The same text gets another number the next time, and a writer cannot see from a 3 what to change.
- **Decision, the judge.**
  - The critic tells the router which model wrote the text (`produced_by.model` of that version). If the router would choose the same one, it takes the next model of the same provider that can write an answer of that length. This also holds for a fallback provider, and for each revision.
  - A model that you chose yourself (`CF_MODEL`, `CF_PROVIDER_MODELS`, an override for the critic) stays, as in ADR-035. The critic never goes to another provider for this: a fallback is for limits and outages only (ADR-010).
  - When the writer had to judge its own text, the review says so (`same_model`), and so do the notes of the step.
- **Decision, the score.**
  - Every kind of text has a list of five or six yes/no questions in `evaluation/checklists.py`. Each is about something a reader can point at: a claim that the brief does not support, a second call to action, a subject line that promises something else. The model copies the words that decide the answer, gives a reason for a no, and says what to change.
  - Code computes the score: the share of questions answered with yes. A no at a question that makes a text unusable (`must`), such as an invented price, caps the score at 0.60, below the threshold of 0.70. A failed check by code still caps it at 0.40.
  - A no whose quote is not in the text is not counted, and the notes say so. An empty quote is allowed, because something can be missing.
  - The critic now also reads the user's sources. Without them, it would call every fact of a repurposed text invented.
  - `CF_CRITIC=scores` selects the critic from before. It stays until a live comparison (`evals/compare_critics.py`) shows that the questions are not worse. Then the losing one is deleted.
- **Consequences.**
  - One no at a `must` question or two at others cause a revision. A single other no gives at least 0.80: the review names it, and the text stays.
  - A review is longer (up to 700 tokens instead of 500). A saved review with scores still opens; it has no questions to show.
  - The rubric of an agent (`AgentSpec.rubric`) stays in the catalog and in the API. Only the old critic scores with rubrics.
  - A campaign at Groq spreads its calls over two daily quotas. If the critic's model is at its limit, the run pauses, as for every other step.
  - Mistral and Cloudflare have no default models, so one model does everything there, and every review says it.
  - The brand check, the safety review and the fact check do not use this rule: they read texts of several writers at once.
- **Measured on 2026-12-29.** Nine drafts for one product: three good ones, and six with one planted defect each. Both critics judged each draft twice at Gemini (judge `gemini-3.1-flash-lite`, 37 requests, [every verdict](benchmarks/2026-12-29-critics-gemini-live.json)).

  | | Yes/no questions | Scores from 1 to 5 |
  | --- | --- | --- |
  | Defects sent back for a revision | 12 of 12 | 6 of 12 |
  | Defects named in the review | 12 of 12 | 10 of 12 |
  | Good drafts sent back | 0 of 6 | 0 of 6 |
  | Same decision twice | 9 of 9 | 9 of 9 |
  | Tokens for each review | 1,243 | 965 |

  The scores let an invented rating, three calls to action and an invented offer pass, with 0.70 to 0.81. At Groq the questions were asked once for each draft. `qwen/qwen3.8-27b` judged the five ads and emails as intended. `openai/gpt-oss-120b` had to judge the four texts of the core copy and gave two reviews; the other two were cut off.
- **What this does not show.** The author of the questions wrote the drafts too, with defects that the questions ask about. Nine drafts for one product, in English, say nothing about other products and languages. A defect counts as named if the review has one of a few words. There are no numbers for Mistral and Cloudflare. The critics got the whole brief here. In a run they see of it only what the writer got (ADR-051), so for the core copy and the emails they do not see the channels. No question about these texts asks for the channels, but the comparison was not repeated without them. The script gives the critic the same as a run since then.
- **Decision after the measurement.**
  - The questions stay. The critic with scores, `CF_CRITIC` and the rubrics for each kind of text are gone. `evals/measure_critic.py` repeats the measurement for the critic that is left.
  - **Room for reasoning.** `gpt-oss` counts its reasoning as output, and when it judges a text, that can take all of 700 tokens. The profile now names what a model may spend on it (`reasoning_tokens`, 800 for `openai/gpt-oss`), and the provider asks for it on top of the length of the answer. This is a matter of the model and not of the critic, so every agent gets it. `qwen` does not reason here and keeps its 700, which its limit of 1,000 output tokens a minute needs. The extra room never takes a request over the 8,000 tokens a minute that Groq allows for `gpt-oss`.
  - **A second try has more room.** An answer that was cut off is asked for once more, in fewer words and with half as many tokens on top, as far as the model allows it. It goes to the same model, so the critic stays another one than the writer.
  - **Measured again at Groq on 2026-12-29**, after this change: the four texts of the core copy, one round, 4 requests ([every verdict](benchmarks/2026-12-29-critic-groq-live.json)). `openai/gpt-oss-120b` gave four reviews, with no second try and 1,838 tokens on average. It sent the three defects back and named them (0.60, 0.60, 0.67), and let the good text pass (1.00). One round of four texts is a small sample.
  - **A "no" about a claim needs the claim.** At Groq the model turned the first question round: it said "no" because the text leaves out the price, and asked the writer to add it. The question now says that a fact that is left out does not count. Code holds the model to it: for the questions about facts and about tone, a "no" without words from the text does not count. If no answer counts against a text and no check by code failed, the review also has no instructions. That case is real: `gemini-3.1-flash-lite` said such a "no" about a good text, code did not count it, and the review still asked for the price. The numbers above are from the wording before.
  - **A review never costs the text.** If the critic gives no usable answer, the step keeps the text and has no score. The step's detail, its notes and a warning in the run say that it was not reviewed, and the Lab counts it as a warning. If only the review of a revision is missing, or the revision itself, the version that has a review is kept. A limit still pauses the run, and a critic that is set up wrongly still fails the step.
- **Properties that nobody gave (2026-12-29).** In a real campaign `gemini-3.5-flash-lite` called a steel bottle "100% leak-proof". Nobody had said so. The audience research named bottles that leak in the bag, and the writer solved the problem. Three things work against this now.
  - **The writers have a rule.** The writers of the core copy, ads, posts and emails take what the product is, does and promises only from the brief (and the core copy). They do not say that it solves a problem of the audience if no given fact shows it. Landing pages, product descriptions, repurposed pieces and visual concepts have the same rule. A repurposed piece may also state what the user's own text says about the product: that text is given, and to keep its facts is the task. An image prompt also shows no scene in which the product does or withstands something that is not given, because a bottle upside down in a bag says "leak-proof" without the word.
  - **The critic is asked about it.** Its first question now names properties, also small ones, and says that a text may tell what a given fact means for the reader. The wording before had no such sentence, and at Groq `openai/gpt-oss-120b` sent a good text back for "You can study late without waking the person in the other bed".
  - **Code knows the loudest words.** `evaluation/properties.py` has a closed list of English words for what can be tested or is certain: "100% ...", "-proof", "-resistant", "BPA-free", "dishwasher safe", "certified", "no leaks". One that is in neither the brief nor the fact sheet gets a note at its field and is an open point in the launch check, as a ninth rule (ADR-049). A person marks it as right in that text, or adds it to the fact sheet for all of them. In a run the critic gets the same finding as a check that failed, which costs no points by itself; there the user's documents count too.
- **Measured: the rule of the writers.** Three products, each with audience problems that the brief does not solve; four texts for each product with the rule and four without it; 32 requests at Gemini (writer `gemini-3.5-flash-lite`, [every text](benchmarks/2026-12-29-writers-gemini-live.json)). Texts that promise to solve such a problem:

  | Product | Problem | Without the rule | With the rule |
  | --- | --- | --- | --- |
  | Bottle | It leaks in the bag | 4 of 4 | 0 of 4 |
  | Children's rain jacket | Drivers do not see the child | 4 of 4 | 0 of 4 |
  | Invoice app | Files get lost | 2 of 4 | 0 of 4 |

  - This is one run with one model. The other three writers read the core copy of the same way, so the four texts of a product are not independent. The words that are counted were chosen after the run, and every place was read.
  - A first run had research without such problems. In it the rule made no visible difference.
  - The rule does not stop everything. With it, the texts still say that an invoice is ready "in seconds" and "instantly", that walks to school stay dry "whatever the weather", and "before our current stock runs out", which nobody said.
  - Another model (`gemini-3.1-flash-lite`) listed inventions in the same texts and came to 10 without and 10 with the rule. It had missed "leak-proof" in all four texts of the bottle. So its list is a hint, and `evals/measure_writers.py` counts by words.
- **Measured: the same rule for pages and pictures (2026-12-29).** The same three products, for landing pages, product descriptions, repurposed pieces and visual concepts. The core copy was given and had only facts of the brief. The repurposer also got notes with the problems of the audience. The run stopped at its limit of 30 requests, 9 of them retries, so 20 of 24 texts exist and the invoice app has none with the rule ([every text](benchmarks/2026-12-29-writers-pages-gemini-live.json), writer `gemini-3.5-flash-lite`).
  - **Repurposed pieces: the rule helps, and it does not hold in every text.** Without it, all three promise to solve what the product does not solve: "The Pioggia rain jacket solves these problems", "Fattura is the web app designed to solve this", and the bottle against leaks. With it, the jacket is clean. The bottle is not: "Tired of your water getting warm by noon or your bottle leaking on your laptop in your bag? The EcoSip bottle is here to help." The "lightweight" of the bottle is gone. The rule stays as it is: one text is too little to change it for, and the notes that this piece had to use were nothing but a list of such problems.
  - **Landing pages and product descriptions: nothing shown.** None of them promises to solve such a problem, with or without the rule. The nearest is a jacket without the rule whose colours "stand out clearly on dreary days". "Durable steel" is on the page of the bottle both ways.
  - **Pictures: nothing shown.** No scene shows the product doing or withstanding something that is not given, with or without the rule. A child in a rain jacket that jumps in a puddle is fine.
  - The list of words (`evaluation/properties.py`) noted nothing in these 20 texts, not even "solves these problems". It has got words for a light weight since then, and notes "lightweight" in one of them, a piece without the rule. Such a promise is left to the critic and to the person who approves the text.
- **Measured: the question of the critic.** 13 drafts for two products, 8 of them with a planted defect, one round with each wording at `gemini-3.1-flash-lite`, 17 requests each ([every verdict](benchmarks/2026-12-29-critic-properties-gemini-live.json)). Both wordings sent 5 of 8 defects and 0 of 5 good drafts back. The new one sent the text with "dishwasher" back and let the one with "light" pass, the old one the other way round. So it is **not shown to be better**. It stays, because no good draft suffered. A run at Groq with the wording before the last change stopped at the daily quota after 3 requests: one defect was sent back, one good draft too, for the sentence above. The last wording was not asked at Groq.
- **A light weight (2026-12-29).** A live text said that a steel bottle keeps water cold "without weighing you down", another that it "adds almost no weight". The audience research had named heavy bags. So the list also has "lightweight", "minimal weight", "without adding bulk", "weighs little" and "not weigh you down". Any weight in the brief or the fact sheet backs these words, because what is light is then a matter of opinion. "A heavy bag weighs you down" is about the reader and gets no note.
- **Measured: the list of words.** Of the 24 texts above it notes the four of the bottle and one of the jacket ("waterproof seams") without the rule, and none with it. "No leaks" came into the list after this run; before, it found three of the four. It noted nothing in 106 harmless English sentences.
- **Items that say the same (2026-12-29).** In a real campaign with a brand, `gemini-3.5-flash-lite` wrote one body, word for word, into three emails with three purposes and three subjects. Asked for other versions of that body, it said the same three times in other words. The critic saw it: it answered "no" to "Does every email say something that the earlier ones did not?" and gave the right reason. One such "no" gives 0.83, so the text stayed, and nobody saw the reason at the text.
  - **One measure in code.** Two texts say the same if at least 70% of their words are common, in any order. What has to be in every text is taken out first: the required sentences of the brand, the key messages and the name of the product. With fewer than ten words left, only equal texts count. The same measure serves the contracts, the changes, the options, the notes and the check for the critic (`agents/repeats.py`).
  - **What is compared.** Email bodies, ad texts, post captions, benefits, answers and bullets, each with the ones for the same platform. Headlines and subject lines are too short for it. Repurposed pieces are left out, because they say one thing in several formats.
  - **The writer is asked once more**, with the names of the items ("email 3 says the same as email 1"), as for a banned term. If that does not help, the text is kept. It can be published, unlike an ad that is too long for its platform. The notes of the step say it, the critic gets it as a check that failed, and each such item has a note at its field.
  - **A changed part** may not become a copy of another item. A text that repeated itself before the change is no reason to ask again.
  - **An option** that says the same as the text now or as another option is dropped. If the person said how the options should be ("more formal"), they may say what the text says now.
  - **A person is never held to it.** Only answers of a model are refused. The note is only at the text and not in the launch check: no one can mark it as right, so an email that is sent twice on purpose would stay an open point for good.
  - **The prompts say it first.** Each email, ad, post and option makes one point of its own and leaves out the facts that this point does not need. A preferred term of the brand takes the place of another word for the same thing, and only where the sentence needs that meaning. "Use its preferred terms where they fit" had led to "Keep your water cold for every day".
  - **An email starts from one fact.** With one point for each, the bodies were different but thin: "This 0.5 litre steel bottle comes with a 2-year warranty and costs 29 EUR." So the writer takes one given fact, looks in the brief and the research for the moment in the reader's day where this fact helps, and tells what happens there, in 40 to 90 words. The first wording asked for the reader first. Every text then began with "When you", and a problem that no fact answers became a promise: a heavy bag gave a "lightweight" bottle. Options for an email or its body have the same sentences. Ads and posts do not: nothing showed that they need them.
  - **No check for equal beginnings.** "All texts begin with the same two words" found one of three such sequences, because "When you" and "When your" are different, and it found a good sequence that greets with "Hi Sara". A check by one word finds every "The ...". It would need a list of words for each language.
- **Measured on 2026-12-29**, in three runs with the brief of that campaign, 24 requests each ([numbers and every text](BENCHMARKS.md#texts-that-say-the-same)). In the first answers, 6 of 9 emails said the same as another one with the prompts of the campaign, and 0 of 9 do now. The repair stays for what the sentences do not reach: with the first of them alone, 3 of 19 emails and 15 of 30 options still said the same.
- **Why 70%.** The share was chosen with the texts at hand. The emails and options above have 65% to 100%. Of the 18 lists of emails, ads and posts in the run with the rule of the writers, it finds three: two ads that are the same word for word, two ads and two emails with the same facts in the same order. In the texts written for the preview of the app, the highest is 52%. There is no gap at 70%. Three pairs just below it have 65% to 67%: two posts with the same last sentence, which is no repeat, and two ads and two emails that make nearly the same point. Those two are missed.
- **The rule against inventions is a part of the cause.** All three of those lists were written with the rule of the writers (3 of 9), and none without it (0 of 9). What a writer may no longer invent, it fills with the few facts that it has, in each text again. That is one run with three products, so it is a hint. The rule stays: a text that repeats itself is easier to see and to repair than a false promise.
- **Known limits.**
  - The critic misses quiet properties. "Fits easily in your backpack" passed in 5 reviews of 5, "the hinge is made for years of opening and closing" in 2 of 2.
  - An invented property that the critic names under another question, such as the one about tone, counts there. The review shows it, but it does not cause a revision by itself. A list of invented claims as a field of its own would solve this. It is left out: it changes the most important question once more without a measurement, and the model that made such a list for the writers missed the loudest claim.
  - **A small model still invents a quiet property that a problem of the reader suggests.** With the wording of now, 2 of 9 emails and 2 of 15 options say that the bottle is light, which nobody gave. The list of words has notes for the ones that were seen, and the next one can be worded in another way. A text needs a person who reads it.
  - The bodies have 38 words on average, where 40 to 90 are asked for. There is no repair for it: a short text is no mistake.
  - The measure for repeats compares words and not meaning. The same point in other words passes. In languages that are written without spaces, only equal texts are found.
  - **Next step: the "no" of the critic at the text.** A "no" that does not cause a revision is only in the notes of the step. The verdict is in the record of the run and not with the version of the text, a "no" without quoted words has no field to stand at, and after an edit the verdict is about an older text.
  - The list has no words for "easily seen by drivers", and none in another language. The launch check says that its rule is about English words. It compares words and not meaning: "not dishwasher safe" in the brief backs "dishwasher safe" in a text, "recycled" backs "100% recycled", and a brief in another language has other words, so there every word of the list gets a note.

## ADR-060 The provider enforces the shape of an answer where it documents that it can

- **Context.** Every contract was asked for in plain JSON mode: valid JSON, but any keys. A wrong key or a text in place of an object costs a second question, which on a free plan is one more of few requests. Groq and Gemini can hold a model to a JSON Schema while it writes. Read on 2026-12-29:
  - **Groq** ([Structured Outputs](https://console.groq.com/docs/structured-outputs)): `response_format` of type `json_schema` with `strict: true`, for `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`, among others. Every key must be required and every object closed; an optional value is a type with `null`. Unions, references and recursion are allowed. Limits of length, count and range are not mentioned.
  - **Gemini** ([Structured output](https://aistudio.google.com/docs/structured-output), [OpenAI compatibility](https://aistudio.google.com/docs/openai)): a part of JSON Schema, also at the OpenAI-compatible address. The limits of texts are removed without an error, some keywords are ignored, and a schema that is too complex gets HTTP 400. The model pages of the four Flash models of 2026-12-29 list the feature.
- **Decision.**
  - A profile names the models that can do this (`strict_schema_models`, exact ids). Mistral, Cloudflare, OpenAI and custom addresses stay in JSON mode, because nobody has checked them.
  - Code writes the schema from the Pydantic contract (`providers/strict_schema.py`), in the one form that both providers document. References are written out, every key is required, an optional one may be `null`. Lengths, counts, ranges and patterns are left out.
  - A contract with free-form keys, a union of two shapes or a reference to itself stays in JSON mode. `tests/test_strict_schema.py` lists which contract takes which way, and fails when one changes.
  - A field that code fills has the type `ByCode[...]` and is not in the schema, so that a model does not write what is thrown away.
  - If a schema is refused (HTTP 400 or 422), the same request goes out once in JSON mode. If that works, this model is not sent that schema again until the program restarts. If the model only failed to meet it (Groq's `json_validate_failed`), it is sent the next time.
  - Pydantic checks every answer as before, and the prompt still shows the shape. `CF_STRICT_SCHEMA=false` switches all of this off.
- **Consequences.**
  - A schema prevents wrong keys and wrong types. It does not prevent a headline that is too long or an invented source, so repairs stay possible.
  - The addresses, the keys and the rule for free providers did not change.
  - Not yet measured with a real model. `evals/measure_structured.py` counts repairs, failures and tokens both ways, with at most 40 requests.
- **Measured on 2026-12-29** at Gemini with eight agents and one brief. The run stopped at 40 requests in its second round, because several answers with HTTP 503 were asked for again. Both ways had 13 results by then ([all of them](benchmarks/2026-12-29-structured-output-gemini-live.json)).

  | | JSON Schema | Plain JSON |
  | --- | --- | --- |
  | Repairs | 0 in 13 results | 2 in 13 results (`ad_copy`, `landing_page`) |
  | Failures | 0 | 0 |
  | Tokens | 13,064 | 16,604 |

  All 13 schemas were enforced and none was refused. Two repairs are few: this shows that the schemas work, not how many repairs they save. The record does not say what the two repairs were about.
- **Changed after the first reviews at Groq (2026-12-29).** `json_validate_failed` has two meanings there. If Groq adds that the maximum of completion tokens was reached, the answer was cut off: it is treated as `TruncatedResponseError`, and not asked for again in JSON mode with the same limit. Otherwise the model did not write valid JSON (`InvalidJsonError`): JSON mode comes next, and if that fails too, the one second try that a cut answer gets. Groq does not report the tokens of such an answer, so the total of the run says that it is incomplete.

## ADR-061 One text changes on request, and code keeps the rest of it

- **Context.** A user who wanted "shorter, and mention the warranty" could edit the text or generate the whole campaign again. A model that is asked for one change rewrites more than that, and it cannot be trusted to say so. Several options in one answer differ more from each other than answers to the same request.
- **Decision.**
  - **A change.** The agent that wrote the text runs again as a run of one step. It gets what it knew then, with the brief, the brand (ADR-055) and the core copy as they are now, the text as `previous_draft` (ADR-040) and the instruction as a new input, `change`. Its contract, limits, banned terms and budget are the same.
  - **One part.** For `emails.1`, or `emails.1.subject`, the model returns only that part. Code puts it into the old text and checks the whole. So the other emails cannot change, whatever the model answers. Fields that decide which limits hold, such as the platform of an ad, cannot be changed this way.
  - **Options.** A new agent, `option_writer`, writes 2 to 5 versions of one part in one call, in the role and with the task of the agent that wrote the text. Code drops an option that repeats a text, breaks a limit or uses a banned term. A repeat is equal to another option or to the part now. A single line must not be any other line of the items either: a model that is asked for a subject also returns the subject or the preview text of another email. A whole item is compared with the others only by its main text, such as the body of an email. It may have the subject of another one, because a person who reads the whole email can see that and change it. Four fields may repeat. One offer has one call to action and often one small line under all its ads ("Free returns"), and the purpose of an email or the mood of a picture only sorts the items. Nothing changes until a person picks one.
  - **Two spare options.** For a part of up to 500 characters, the model is asked for two options more than the user wants, and the user sees as many as asked for. So a dropped one costs neither a choice nor a second call. A longer part, such as most emails, gets no spare ones: they could cut the answer off. If there are still fewer than asked for, the app says so and why. The model is asked again only when none is left.
  - **The rules of the writer hold.** Both requests start with the role and the task of the writer, from one place in the code (`StructuredAgent.request`), and show only the fields of the brief that it reads (ADR-051). So a rule that a writer gets later also holds for a change of its text.
  - **The text is no source.** In a sentence that is written again, facts come from the brief, the user's sources and the request. A claim that is only in the text is left out, because an earlier answer may have made it up. Sentences that the request does not touch stay as they are.
  - **Versions.** Both make a new version, with the origin `refined` or `variation` and the instruction as its note. The version keeps the brief digest of the text it came from: one new email does not make the others follow a new brief.
  - **Who wrote it.** A changed or picked text is a model's text: to ask for a change is not to edit. If a person had edited the version that it was made from, the new one keeps that (`produced_by.edited_before`), and the exports still say "edited by a person" (ADR-057).
  - **Edited meanwhile.** If there is a newer version when the change is finished, it is not added. It waits next to the options, with what it would change, and a person adds or drops it.
  - A request is a run of the campaign. So there is one run at a time, and it can be cancelled, paused and resumed. A failed or paused generation has to be resumed or cancelled first, because a new run takes its place. It is not added to the campaign history in the memory.
  - **The next generation reads the changed text** (ADR-051). A person wanted these words, so they count as an edit: the steps after the text are written again from it. The run itself is marked in the database (`campaign_runs.one_text`). It is not one of the last 10 runs from which a generation takes steps over, or ten small changes would push the generation out. The page Strategy leaves it out for the same reason. The page Runs lists it like any other run.
- **Consequences.**
  - A request needs one model call when nothing has to be repaired, and at most four.
  - The marketing plan and the article are written in other ways and cannot be changed by a request. Neither can a text whose run file is gone.
  - A whole text that is too long for one answer can only be changed in parts.
  - Code cannot check whether the change is what the user meant. The comparison of the two versions shows it.
  - A fact that a person wrote into the text and not into the brief can be lost when its sentence is written again. It is safe in the brief, or in the request.
  - **Measured once** with `evals/compare_refine.py` and `gemini-3.5-flash-lite` on 2026-12-29: 16 model calls. The provider answered 503 seven times, and these requests were sent again. All 4 changes met their request, and all other fields stayed word for word the same (11 of 11, 11 of 11, 15 of 15, 13 of 13). One of the four was no test, because the text met it before; the script now asks for something else and says so when this happens. Both sets had 3 options, and code dropped none. In two emails that it wrote again, the model kept a property that the brief does not have ("100% leak-proof").
  - **Measured again** on the same day, with the rule that the text is no source: the planted claim was gone, and 4 of 5 changes were met. Three of the six options only repeated a line of the text or of an older version, so code compared them with the same kind of line in the other items. After that, 1 of 11 options was still a repeat, a preview text offered as a subject. This is why code looks at every line now and asks for spare ones. The details are in [BENCHMARKS.md](BENCHMARKS.md#measurements-of-one-part).
  - An option can still be a line of an older version. The model does not see the older versions, and code does not look: such a line is in no other place of the text, and a person who picked something else before knows it when they see it.

## ADR-062 The assistant proposes, code checks, the user applies

- **Context.** Questions such as "which texts still follow the old brief?" and wishes such as "a calmer tone" are easier to write than to find in the app. But whoever answers them has read the brief, the texts and the notes, and any of them can hold words of a stranger, for example copied from a web page. A model that has read such words must not trigger anything that matters.
- **Decision.**
  - **Text and typed proposals.** An answer is plain text and up to three proposals: change fields of the brief, give a fact another value (ADR-048), change a text or a part of it (ADR-061), or write one text from the brief. There is no other action, and the agent has no tool. To approve a text, to launch the campaign and to send a text to the webhook (ADR-064) stay with a person who has looked at it, so none of them is a proposal.
  - **Checked twice.** When the answer arrives, code looks up every name in it, checks every new value with the rules of the brief, and adds the old value itself. What does not hold is left out, and the answer says what and why. When the user presses Apply, code checks again that everything is as it was shown: the revision of the campaign, the old values, the revision of the fact, the version of the text, the plan and its model calls. If not, it is refused with the reason, and the proposal stays open.
  - **One text means one text.** "Write the emails again" is planned like the same request on the plan page (ADR-051): the proposal names every text that would be written, and the calls. That is one call for the emails of the full campaign, two where the workflow has a critic for them, and more only if a text before them does not fit the brief any more.
  - **The same way as by hand.** A proposal is applied through the services that a click uses, so their rules, versions and limits hold. It is `open`, `applied` or `dismissed`, and of two clicks only the first counts.
  - **A new fact changes no text.** The proposal names a fact that is on the sheet, with its old and its new value. It cannot add or remove one. The texts keep the old value until the user replaces it on the page of the facts, one text at a time as in ADR-048.
  - **What it reads.** Code builds the prompt within 4,000 tokens, counted on the safe side: the brief, an overview with the dates and what is approved, the fact sheet with the texts that still have an older value, the imported results, the texts that the question names or that is open, the last three questions with their answers, and a summary of the ones before. The summary comes with the answer, so it costs no call. All of it is framed as untrusted, earlier messages too. Only the new question is not.
  - **One name for a place.** The model reads "email 2, body", as the app calls it, and names the part to change in the same way; code looks the place up. It first read `emails.1.body` with the rule to say "email 2" to the user, and in live answers it still wrote "posts.4 in the data" and "variants.3".
  - **Results are told, not explained.** Code gives it the sums of ADR-056 as the page Results shows them: the total, each channel, the state of each target, and by name what is unknown. Without an import it hears that there are no results. These sentences are not about "the user", because a model copied that into its answer to them. The numbers do not show why something went well, so the prompt forbids a cause as well as an estimate and a forecast. Numbers of single days and texts are not told: two texts can only be compared with the test on that page.
  - **No invented numbers.** The prompt forbids results that are not in the data. Code also lists every number of the answer that the campaign does not have, and the app shows them under the answer.
  - **The language of the last message.** An answer is in the language of the question, not in that of the brief or of the conversation. The prompt says this after the question, and the model names the language of the message in its JSON before it answers. Nothing reads that name. The rule alone did not hold, neither among the others nor after the question: with it, the three English questions after a German one were answered in German. Code does not name the language to the model. `guess_language` needs eight words, which many questions do not have, and it took a short German and a short Dutch sentence for English.
  - **Not a run of the campaign.** An answer is a run of one step with a budget of its own, so it can be stopped and it never takes the place of a generation. Its engine keeps runs in memory only: the conversation is in the database and in no run file. Its model calls are in the log like all others (ADR-063), without the question.
  - **Not in the library.** The agent is no step of a workflow, so it is in a registry of its own.
- **Consequences.**
  - An answer needs one model call, at most three with a repair and a cut-off answer.
  - The assistant is the only agent that reads the fact sheet. It writes no text of the campaign, so the rule of ADR-048 holds: a writer knows a price only from the brief, or from the request for a change.
  - A value that the assistant proposes for a fact can be wrong like one that is typed in, and from then on the texts are compared with it. The source of the fact stays as it was, and the proposal shows it.
  - The conversation belongs to one campaign and one user. It can be deleted, and it goes with `memory forget`.
  - When the server stops while it answers, the question stays and can be asked again. A second server on the same data sees by the lock of the run that it is still being answered (ADR-052).
  - Code cannot tell whether a proposal is what the user meant, or whether an instruction in the data led to it. The old and the new value are there to be read.
  - Finding the texts for a question is a comparison of words. A question that names none, or asks about all, gets as many texts as fit, the best match first.
  - Code cannot tell a cause in an answer from a fact. `evals/compare_refine.py` asks a real model for one that the data does not have, and a reader judges the answer. The script also asks in German and then in English, and counts whether each answer is in the language of its question.
  - No model reads an imported file (ADR-056), but the assistant reads the names of its channels. They are framed like the texts.

## ADR-063 Runs are observed through their record and the log, not through a new service

- **Context.** To find out why a run was slow, expensive or broken, one had to open the Streamlit app or read a JSON file. The log of the API had no level, no redaction and nothing that joins a line to a request. OpenTelemetry has names for model calls, but on 2026-12-29 all of its GenAI conventions are still in development, and they moved to a repository of their own in the summer.
- **Decision.**
  - The events that a run record keeps are the only source. The log lines and the pages of a run both read them, so they cannot disagree, and there is no second store and no exporter.
  - `CF_LOG_FORMAT=json` turns each event and each API request into one JSON object per line. The default stays text for people, without these extra lines.
  - A model call uses the names of the conventions where one fits (`gen_ai.provider.name`, `gen_ai.response.model`, `gen_ai.usage.input_tokens` and others). What they have no name for, such as `retries`, has a plain name of ours. The keys in stored records stay as they are, so old records need no change.
  - The page Strategy reads audience, market and positioning from the record too, from the newest run that has them. They get no versions and no editor: a person changes them at an approval, or with a new run. If a record was deleted, its research is gone, and the page says so.
  - The page Settings only shows how the server is set. A key in `.env` stays where the operating system protects it, and a page that writes there would be a way to change it from a browser.
  - A person can pause a run. The engine then starts no further step and keeps what is running, so nothing that was paid for is lost. It is a flag in the process that executes the run, like a cancel, and not a new state.
  - A run of another server is shown as running, because its file lock says so (ADR-052), and only that server can pause or cancel it. The command line and the Streamlit app hold no lock. So a run without a campaign that no server executes is called "Interrupted, or runs elsewhere", and the app asks before it resumes one.
  - A step that was taken over from an earlier run (ADR-051) names that run and is not counted as work of this one. The page Strategy names the run that found something out, not only the one that used it last.
  - The server makes an id for each request. It is in the answer and in every log line of the request, also of the run that the request starts. An id from a client is ignored: a stranger's text does not belong in a log.
- **Consequences.**
  - A log collector can count, group and alert without code here. If the conventions change a name, one function changes (`orchestration/run_log.py`).
  - A record keeps its last 500 events. The log has all of them.
  - There are no traces across services. The program is one process, so the run id and the request id say the same.

## ADR-064 A signed webhook for approved texts, sent when a person asks

- **Context.** An approved text had to be copied by hand into the program that publishes it. Connections to single services would each need an account, a library and a review of what they may do.
- **Decision.**
  - One webhook per server, set in the environment. The API cannot change the address: whoever has a key could otherwise send requests from the server to any place.
  - **A person asks for every delivery.** An approval says that a text is right; sending says that it should go out now. Between the two there can be an open launch check, or other texts of the campaign. `CF_WEBHOOK_ON_APPROVAL` joins them for those who want that.
  - The format is Standard Webhooks: HMAC-SHA256 over id, time and body. A format of our own would have no libraries.
  - A delivery is a row in SQLite, and a thread of the server sends what is due. No queue server is needed. A row is claimed for two minutes before it is sent, so two servers on one database do not send it twice, and one that dies loses nothing.
  - The row has no copy of the text. The version cannot change, and reading it again before each attempt also reads the approval again: one that was taken back, or given for an older brief, stops the retries. An old price does not go out because of a receiver that was down.
  - The connection goes to the address that was checked (`PinnedTransport`), and redirects are not followed. Fetching web sources uses the same transport.
  - Six attempts within about six hours. An answer such as 404 ends them at once, because a person has to correct something. What waited for more than a day is not sent: a text that goes out long after everybody forgot it does harm.
- **Consequences.**
  - A message can arrive twice, if an answer gets lost. Receivers have to compare the id.
  - With several API keys, all tenants share the webhook.
  - The answer of a receiver is not kept, only its status.

## ADR-065 Python 3.11, one image with the app, and backups in one file

- **Context.** On 2026-12-29 the newest FastAPI, Starlette, Uvicorn and Streamlit all needed Python 3.11, so on 3.10 pip installed old releases that get no fixes. The Docker image had no campaign app. Somebody who wanted to keep their data had to know which three places hold it, and could not copy the database safely while the server ran.
- **Decision.**
  - The floor is Python 3.11 (supersedes ADR-016).
  - The image is built in two steps: Node.js builds the app, and the second image takes only the result. It serves the app and the API on one port (ADR-044 had left this open). All paths point to the volume.
  - A wheel contains the app if it was built. The program says what is missing if not. Building the app inside `pip install` was rejected: it would make Node.js a hidden requirement of every installation from source.
  - `campaign-forge backup` writes the database, the runs and the saved briefs into one ZIP file with a manifest of sizes and hashes. The database comes from SQLite's own online backup, in one step. The runs follow: a campaign takes over what its run has finished whenever it is read, so a run that is newer than the database does no harm, and the other way round it would.
  - The copy is cleaned before it is written: no browser sessions, no configured key in any text, no space of deleted rows.
  - `restore` checks everything first, refuses while another program uses the database, and renames what is there. It never merges two sets of data.
- **Consequences.**
  - Ruff's rules for `datetime.UTC` and `StrEnum` are off. The first is only another spelling. The second changes how a value prints.
  - A backup needs free disk space for a copy of the database, and a restore for a second set of the data, until the person deletes the renamed one.
  - The file is not encrypted. A password would be one more thing to lose, and programs for that exist.
  - A backup from an older version can be restored by a newer one, not the other way round.

## ADR-066 Deleted text is written over at once

- **Context.** SQLite marks the space of a deleted row as free and leaves the text in it. The log beside the file keeps old pages, and the search index only marks deleted words. `memory forget` wrote the whole file again, but nothing else did. That is too slow for one note or one campaign, and `VACUUM` fails while another program uses the file.
- **Decision.**
  - Every connection sets `PRAGMA secure_delete=ON`. What is deleted or replaced is then overwritten with zeros.
  - A deletion ends with `wal_checkpoint(TRUNCATE)`: only then is the file itself changed, and the log empty. If another program keeps it from working, the deletion still counts, and the log of the server says what is left.
  - After a deletion the search index is merged (`optimize`). The option `secure-delete` of FTS5 is about four times faster at 2,000 notes. It was rejected, because SQLite before 3.42 cannot read an index that used it, and a backup can move to such a computer.
  - `memory forget` still writes the file again, for what earlier versions left there.
- **Consequences.**
  - Measured on 2026-12-29 with `scripts/load_test.py`, three times each way: no difference that is larger than the one between two runs of the same code (104 to 116 requests per second before, 109 to 117 after). A deletion itself takes longer: 15 ms instead of 4 for a campaign out of 1,000, and 0.16 seconds instead of 0.01 for a note out of 2,000, which is the limit.
  - A new kind of deletion has to say so: `Database.write(deletes=True)`.
  - Runs in files of their own are deleted, but not written over. On an SSD that would promise more than it does.

## ADR-067 What people change in the texts is counted, and only a person draws a conclusion

- **Context.** Every generated text, every edit and every approval is stored. Together they say which agent writes texts that people keep, which words a brand does not want, and whether the critic's judgement is worth its model calls. Nobody could see it.
- **Decision, how much is kept.**
  - A generated text is compared with the last version of it that a person approved, by code, field by field and word by word. Punctuation, capital letters and moved items are no change. The page Runs shows it for each agent and prompt version, in words and not only as a percentage.
  - The version tree is followed. A restored version continues the story of the version it repeats. A copied text did not begin here, so it is not counted. Neither is a text that a person changed while its run waited: the agent did not write it.
  - A value that "Replace" took from the fact sheet counts as kept, also after a second correction and next to an edit. The text was right when it was written.
  - Texts without an approval are left out, because nobody has decided. A text is only counted as "written again" when a run wrote it again for the same input (the fingerprint of ADR-051) and it was never approved. A text that was written again for another brief was not refused.
  - Texts of the offline demo count only in the offline demo.
- **Decision, suggested words.**
  - A word or phrase (up to four words) is suggested as a banned term of the brand when a person took it out of at least 4 approved texts, in at least 2 campaigns, and out of at least 80% of the approved texts that had it. It must be gone from the whole text, by the same rule as a banned term.
  - Not counted: texts of which less than half is left, texts that a model changed on request, corrections from the fact sheet, numbers, links, merge fields, words of the brief, the name of the brand, and its preferred terms.
  - A phrase does not start or end with a word that at least half of the approved texts have, such as "our". So there is no list of stop words for each language.
  - A person accepts or rejects. Nothing changes by itself. Either answer is final: the phrase is not suggested again, and neither is a part of it with the same evidence.
  - The suggestions are on the page of the brand. A banned word changes the brand, so the texts of its campaigns are outdated then, also the approved ones. The page says that before somebody presses "Ban". While the form of the brand has changes that are not saved, no word can be banned, because one of the two would be lost.
- **Decision, the critic.** Its verdict (passed or not) is compared with what the person did. A person agrees with a text who approves it with at most every tenth word changed. They disagree if the critic passed a text that was changed more or written again, or did not pass one that was approved like that. The page says "often" if this is so for more than half of the texts of a kind. Only the prompt version of the critic that is used today counts.
- **The minimum counts.**

  | What | Minimum | Why |
  | --- | --- | --- |
  | Share of kept words | 10 approved texts | One text that is thrown away as a whole moves the share by about 10 points. With 3 texts it would be 33. |
  | The critic and you disagree often | 10 texts, and more than half | If they really disagree on a quarter of the texts, 6 of 10 happen by chance in 2 of 100 cases. For 3 of 5 it is 10 of 100. If they disagree on 7 of 10 texts, it is found in 85 of 100 cases. |
  | A suggested word | 4 texts, 2 campaigns, 80% | If a person takes out any word with a chance of 15%, a word that is in 4 texts is gone from all 4 in 5 of 10,000 cases. For 3 of 3 it is 34 of 10,000, and a brand has hundreds of words. |

  Below the minimum the page shows the counts, "Not enough yet: 3 of 10", and no percentage.
- **Decision, what is stored.** Nothing about the edits: the numbers are computed from the versions when the page asks. Migration 8 adds what a version did not say: the critic with its prompt version, whether it passed the text, and the fingerprint of the input. It also adds the table of answered suggestions, with a hash in place of the phrase, because the phrase comes from a private text. `memory forget` deletes all of it, and nothing is sent anywhere. A deleted brand takes its answers with it: the next brand with that name gets the same key. The memory store does that, because the command line and the Streamlit app delete brands there too.
- **Consequences.**
  - The newest 200 texts count. For 500 texts of 1,000 words, each edited twice, the numbers took 2.3 seconds and the suggestions 4.5 on a busy laptop. For 200 it was 0.9 and 1.9. There is no cache that could show old numbers.
  - For versions from before migration 8 the critic's verdict is unknown. They count for the share of kept words only.
  - The share says how much people change, not how good a text is. Somebody who approves without reading gets 100%. Different people, brands and languages are in one number. In a language that writes no spaces, a clause counts as one word.
  - The comparison says nothing about the revisions that the critic caused: only the last text is known.
  - A deleted campaign takes its counts with it.
- **Left out: turning the critic off for one kind of text.** The critic is a setting of a step (`review`), and the settings are part of the step's fingerprint. Without it, every finished text of that kind would be written again in the next run, and the engine refuses a workflow with a disabled critic. It needs a stored choice for each kind, a rule in `orchestration/reuse.py` that a reviewed text also holds where no review is asked for, a line in the plan, and a switch. It would also end the comparison for that kind. It is worth it when somebody's numbers ask for it.

## ADR-068 The preview is the app itself on a recording, without a server

- **Context.** Someone who looks at the project wants to see the campaign app before installing it. The free hosts for a server sleep and lose their disk (ADR-030), and a public server would hold what strangers type. A static host such as GitHub Pages has none of these problems, but it cannot run Python.
- **Decision.**
  - The preview has the pages of the app and no copy of them. `web/src/api/client.ts` sends every request through one replaceable layer (`answerWith`). The entry of the preview puts a recording in its place. Nothing in `web/src` knows about it, a lint rule keeps it so, and the build of the app does not contain it.
  - `scripts/record_preview.py` takes the real server through a sample campaign, with `CF_PROVIDER=fake` and the sample texts in `web/preview/texts.json`. It then asks for everything that the schema of the API can be asked for with GET, and writes the answers to `web/preview/sample.json`. The clock and the ids are fixed, so a new recording differs only where the program does.
  - The texts of the offline demo are too thin to show an editor, so the sample has its own. They say nothing about the product that the brief in the script does not say. A gap, `[countries]`, and a word that the brand of the sample does not use are there on purpose, so that the notes, the launch check and the brand check have something to show.
  - The numbers on the page Results come from `web/preview/sample-data.csv`. They are made up, and the page says so above them.
  - `tests/test_preview.py` compares every recorded answer with `docs/openapi.json`, with all its fields, and fails if a GET endpoint has no recorded answer.
  - A visitor can save a text as a new version, restore, approve, mark words as right, and compare. This only stores and shows what the visitor did. The notes, the limits, the launch check and the brand check are recorded, and no rule of the server is written again in TypeScript. So new words are not checked, and the page of a text says so. Where the key messages of the brief stand is not said about new words either.
  - The comparison with a visitor's own version is the one exception, a short one: it names the same fields as the server, but marks one piece in each field and not every word. A test compares the fields with all recorded comparisons.
  - Everything else is for reading. A page that is not in the list of `web/preview/pages.tsx` has no buttons, its fields are disabled, and one sentence links to the installation. A new page is therefore safe without a line, and gets one when it can do more. The pages Calendar, Results, Brands, Audiences and Brand check came later and needed none to work.
  - What only a model or another program can do is not there: generating, asking for a change of a text, the assistant, the webhook, a brand from a website, and the verdict of a model in the brand check, which says "Not judged". The page where a visitor would look for one of them names it in a sentence. The sample has one campaign, so the search, the order and the menu of the table are left out too.
  - What the app learns from edits (ADR-067) is left out. It needs ten approved texts of an agent, or four edited ones in two campaigns, and the sample is one campaign. More of them would be made-up use that looks like a measurement.
  - What a visitor changes is kept in memory. A reload brings the recorded texts back, and the banner on every page says so. Nothing is stored, so there is nothing to clean up, and a new recording never meets old data.
  - The policy in the page allows scripts, styles, fonts and pictures from its own host, and no request (`connect-src` falls back to `'none'`). There are no cookies.
- **Rejected.**
  - *A service worker that answers `/api/v2`.* The app would need no change, but the first visit has to install it, private windows can refuse it, and an old one can stay after an update.
  - *Python in the browser.* It would run the real rules, but needs many megabytes and a policy that allows compiling code.
  - *Keeping the changes in the browser's storage.* It would need a way to reset them and a rule for old data after a new recording, for a visit of a few minutes.
- **Consequences.**
  - A change of the API can make the recording out of date. CI says so, and one command records it again.
  - The recording is about 500 KB of JSON in the repository and in the script of the preview, which has about 200 KB when it is compressed.
  - Publishing is a workflow that only a person starts.

## ADR-069 The campaign app has a navigation at the side, sheets and icons, still in plain CSS

- **Context.** The campaign app of 2.2 worked, but it was hard to scan. Everything that could be opened was an underlined blue link, also each row of a table and its actions. The header, the title and the tabs took 185 px before the content began. All parts were on one white page between black lines, a status looked like a button, every date was written out in full, and the calendar was a list with a third of the screen empty.
- **Where the ideas come from.** The structure was compared with open products and design systems: the grouped navigation and the row menus of [shadcn-admin](https://github.com/satnaing/shadcn-admin), the steps of colour and space of [Radix Themes](https://github.com/radix-ui/themes) and [Primer](https://github.com/primer/css), the dense tables of [Twenty](https://github.com/twentyhq/twenty), and the preview beside the editor of [Mixpost](https://github.com/inovector/mixpost). No code of them is in the app. The last two are under the AGPL, so they were only looked at. The colours and the font stay those of Campaign Forge.
- **Decision.**
  - The main pages are in a column at the side, with an icon and a name. Below 64 rem, and while the assistant is open below 100 rem, only the icons are left. Below 40 rem the pages are in a menu behind a button. The name, the status and the actions of a campaign are in one line above its tabs, and the content begins at 108 px.
  - What belongs together is on a sheet: a tinted page, white panels, thin borders. Only a menu or a dialog has a shadow, because only these are above the page.
  - A row of a table opens with a click anywhere on it. It is one real link that covers the row, so the keyboard, a new tab and a screen reader treat it as before. Links in a sentence stay underlined. What is done rarely is in the menu of the row.
  - A status has an icon and a word. A date says "2 days ago" for a week; the exact time is in its title and in the text for screen readers.
  - The calendar shows weeks, or a list. A phone starts with the list.
  - A person can choose light, dark, or what the system says. The choice is kept in the browser, and nowhere else.
  - The styles stay plain CSS with one set of variables in `web/src/styles.css`. Menus and dialogs are those of the browser (`popover`, `dialog`).
  - One package is new: `lucide-react` (ISC) for the icons. Only the icons that are used are in the build.
- **Rejected.**
  - *Tailwind or a component library.* About 12,000 lines of tested components would have been written again. What was wrong was the layout, which a library does not decide.
  - *Tiles with numbers on the first page.* It says what waits for a person instead, and that comes from the same data.
  - *A command palette.* There are five main pages.
- **Consequences.**
  - The script and the styles together are about 4% bigger.
  - Every colour is defined once for light and once for dark. Text holds at least 4.5:1 and the borders of controls at least 3:1 in both. The browser tests measure it with axe on every page.
  - A page of the preview (ADR-068) can hide what needs a server only by the names of its parts. A new part needs a look at `web/preview/preview.css`. The calendar works there now, because its views need no server.
  - The build writes the licences of the packages in it to `licenses.md`.

## ADR-070 Approved posts go to Buffer and approved emails to Brevo, as drafts

- **Context.** An approved post still had to be copied by hand into the program that publishes it, one after the other. The webhook (ADR-064) solves that only for people who run a receiver. ADR-064 avoided connections to single services, because each needs an account, a library and a review. Two services with a free plan and a public API cover most of it: Buffer reaches the social networks, Brevo sends emails.
- **Decision, what the app may do there.**
  - A post or an email arrives as a draft. A post can also be scheduled for its day in the calendar, if a person chooses that in the dialog. Nothing is published or sent at once, and there is no setting for it.
  - The clients can only do this. For Buffer there is one mutation, `createPost`. For Brevo there is `POST /emailCampaigns`, and everything else is a GET. The key for Brevo could also send and delete campaigns, because Brevo has no smaller access that allows a draft. A test fails if any other request leaves.
  - A person sends each post and each email alone and sees the exact text before. The approval is read again right before the request leaves, after everything that Buffer had to be asked.
  - The words have to be the ones of the moment the person sent them off. The link of a campaign is not a part of what is approved: if the landing page or the name of the campaign changed meanwhile, nothing leaves, and the person opens the dialog again.
- **Decision, no repeat without knowing.**
  - Neither service has a key for idempotency, so the same request twice makes two posts. A webhook can be repeated without harm; this cannot.
  - The server tries again by itself only if certainly nothing was made: no connection, or "too many requests". It respects the pause that the service asks for.
  - The database notes that a request leaves before it does. If no answer comes, if the service answers with an error of its own, or if the process dies in between, the state is `unknown`, and a person looks there first.
  - An attempt holds a delivery for two minutes. One that takes longer has lost its turn to the next attempt: it may neither send nor note its result. Else, with two servers on one database, the late one could mark as failed what the other one is just making, and a person would send it a second time.
  - What was sent before has to be named to send it again (`after`). A double click and a second tab do not know it and get 409.
  - The list of deliveries is what knows it, and it keeps 1,000 for each API key or team. When it is full, failed tries and rows that a later one replaced go before a row that says that something is there.
- **Decision, one queue.** The table of the webhook got a destination, a part and what was made there (migration 9), and `services/deliveries.py` sends for all. Buffer and Brevo have a thread of their own, so that a slow receiver of the webhook does not hold them up. Restoring a backup turns what waited for them into `unknown`, because the old server may have sent it.
- **Decision, small things with a reason.**
  - The calendar gives the day, and the person only the time, on the clock of the channel. Another day would make the calendar wrong. The browser computes the moment, because Python on Windows knows no time zones without another package.
  - A draft in Buffer has no date: its documents do not say what one would do.
  - If Buffer answers that a post that was to be a draft is scheduled, sending or sent, the delivery is `unknown` with those words. A real account kept its draft as one, so this is a guard and not something that was seen.
  - Texts of the offline demo can only be drafts.
  - The hosts are fixed in the code. Tests hand the service other clients, so no setting can lead a key elsewhere.
  - The words of a service are shown, but no log gets them, and the key is taken out. An IP address stays in only on a server with at most one API key, because Brevo names the address of the server. A team counts as a key does (ADR-073).
- **Rejected.**
  - *Sending several posts at once.* Each goes to a public channel, and the free plan of Buffer takes 10 scheduled posts per channel. If some of them failed, that would need a page of its own.
  - *Uploading pictures.* The app makes none. Networks that need one get a draft.
  - *Changing or deleting what is there.* It would need more rights, and the person may have worked on it.
  - *The packages of the services.* Each needs three requests, and `PinnedTransport` already checks the address.
- **Consequences.**
  - The tests use a server that behaves as the documents said on 2026-12-30. On that day one draft post, for a channel on X, and one draft email were made in real accounts and read back: both were drafts without a time, the email without recipients. A post with a time and the other networks were not tried there. What the documents leave open is treated as "unknown" or shown as it came.
  - The real account showed one thing that the documents do not say: Buffer gives a post that is not out every number with the value 0. The client leaves those out, so that a number that nobody counted never reads as zero.
  - The keys belong to the server, so all its tenants share the two accounts, as with the webhook.
  - The app does not notice by itself what becomes of a draft. A person can ask on the page Results how a published post or a sent email did (ADR-075).

## ADR-071 A campaign has sources of its own: text that its research reads as evidence

- **Context.** The command line, `/api/v1` and the Streamlit app give the user's own documents to the research (ADR-029). A campaign in the campaign app had no place for them, although a customer interview or survey notes say more about an audience than a model knows. The research also read little of what it was given: each document was cut after 700 characters, and of ten documents the last two were left out. Nothing said so.
- **What a source is.** A text that a person puts into a campaign, with a title and, if the person likes, an address and a date. It is material: the steps that find something out read it as evidence, beside the results of a search, and a finding that rests on it names it. The page Strategy shows which one, and the words.
- **What it is not.** It is no fact. What a text may state as true is still in the brief and in the fact sheet (ADR-048), and no check of a text looks into a source. A competitor's page says "the lightest bottle there is", and that must not make it true in an ad. It is also no text of the campaign: it has no versions and no approval, and it is in no export. The campaign report only names the sources that a finding rests on.
- **Decision.**
  - **Text only, pasted or from a `.txt` or `.md` file** that the browser reads. The server gets words and never a file.
  - **The address is a note.** The server does not open it. A page that is opened needs the checks against forged addresses (T4 in [SECURITY.md](SECURITY.md)), a rule for `robots.txt`, and an answer for every page that needs a login or a script. The person who has the page open can copy the part that matters.
  - **Limits: 10 sources of 20,000 characters.** Whatever is longer is refused with the number, and never cut when it is saved. A key of the server that somebody typed into a source is replaced by `[REDACTED]`, which can be longer than the key was: a source that is over a limit only with that mark is refused too, like a brief. What counts for a model is smaller: the free tier of Groq allows 8,000 tokens a minute for `gpt-oss`, which a request with its answer must fit into, and the estimate of a request counts three bytes as one token. So **all sources together get 6,000 bytes of a request** (3,000 for each of the two steps of `seo-content-pack` that read them). That is 6,000 characters of English, 3,000 of Arabic script and 2,000 of Japanese. A limit in characters would let Japanese sources fill three times the room, and the first step of a campaign would be refused.
  - **What is sent of a title and an address counts too.** The research names each source in a line with its title, its date and where it is from: its address, or else `user:` and the title once more. The two steps of `seo-content-pack` send the title and the date. A title is sent whole. Of an address a request has the first 200 characters. The texts share what these lines leave: short ones are read whole, and long ones share the rest from their start. Ten sources with the longest titles and addresses leave fewer than 200 characters for each text, and ten titles of 200 characters in another script leave none: the page then says that nothing of a text is read. Tests hold the largest request of the research below the 8,000 tokens. With ten sources at every limit, and with ten of 20,000 Japanese characters, it is estimated at about 4,100. With ten titles of 200 characters that take four bytes each, which is the most that sources can add, it is about 7,400 for a short brief.
  - **Nothing is cut in silence.** The same function (`domain/sources.py`, `readings`) decides what a step sends and what the page says beforehand: "Only the first 5,982 of 18,000 characters are read", and for a long address that only its first 200 characters are. The step notes both too. Behind a finding, the page Strategy shows of a source the part that the step read, and where it is cut, the same number: nobody checks a finding against words that the model did not have. The numbers for a person are characters, whatever the room is counted in. Page and step count the sources in the order of a run, because of sources of one length one gets what is left over.
  - **A step declares how much it reads** (`InputSpec.room`: the bytes, and whether it sends the address), so the page needs no list of agents. The steps of one campaign type that read sources declare the same, because the page has one number for each source. A test holds them to it.
  - **A change of a source is a change of the campaign.** It raises the campaign's revision, so a plan that was approved before it does not start. The settings digest of a run (ADR-049) has a third part for the sources, and a text says `outdated_by: ["sources"]`. A new run repeats the steps that read them and what is built on those (ADR-051). That is every step of today's campaign types, because the research comes first and everything else is built on it. A text beside the research would stay: it is outdated by the sources only if a step before it reads them. Every change of a source counts: its title, its address, its date and its whole text, also where no request has it, like the end of a long text, or the address in `seo-content-pack`, whose steps do not send it. That is a rule that a person can follow, and the plan shows the calls before anything runs. The order of the sources does not count.
  - **Sources as they were bring their texts back.** A source that is removed and added again changes nothing. One that is removed after a run brings back the texts from before it, as new versions and without a model call (ADR-051). A version that a run brings back is right for what that run was started with, like a text that it writes. That holds for the newest version of a text too, when it was written with other sources and the run takes it over: what its step read said the same then as now.
  - **Each source has a revision,** so two windows cannot overwrite each other.
  - **The same text from the same place is one source.** The research tells the entries of its evidence apart by the text and by where it is from: the address, or the title where there is none. The date does not count. A second source that is the same in both would be one entry of a request where the page lists two, so it is refused when it is added or changed, with the title of the one that is there. Two long sources from one place can still be one entry when the part that is read of them is the same and they are equally long, because the id of an entry follows from what is read.
  - **The writers do not read the sources.** They get the findings, with their basis. Only the blog writer reads them itself, as before. So a text cannot say which source it rests on, and the app does not pretend that it can.
  - **A source is untrusted.** It goes into a request in the same frame as before, as data and not as instructions. An id of evidence that somebody wrote into a source is broken up, so it cannot pass for another entry: in the research, and where the fact checker quotes a source beside a claim.
  - **Storage:** migration 11, the table `campaign_sources`. A duplicate of the campaign gets copies, and a backup has them. A source that is changed, removed or deleted with its campaign is written over in the file (ADR-066). The record of a run keeps its copy as long as the campaign exists, because the record says what the run knew.
- **What this changed in the prompts.** Research with sources asks for the id of the source in each finding that rests on it. Before, "the user's own documents" was enough, and nobody could look it up. `audience_research`, `market_research` and `competitor_research` therefore have a new prompt version, as do `keyword_research` and `blog_writer`, which share their characters fairly now, and `fact_checker`, which gets the passage that fits the claim, from what the research read of a long source, instead of its first 500 characters. **Without a source, the requests are the same to the letter.** A list (`SAME_WITHOUT_SOURCES`) says so, and a campaign from before keeps its finished steps. A test compares the requests: it holds the digests of what the version before asked without a source, with and without a search, so a prompt that changes again is noticed even where its version stays.
- **Rejected.**
  - *PDF and Word files.* Each needs a parser for files of strangers, and what comes out of a table or two columns is often in the wrong order. A program that shows the file can copy its text.
  - *A summary of long sources by a model.* It costs calls of a small daily quota, and the finding would rest on words that nobody wrote.
  - *Picking the parts that fit, by words or with embeddings.* It would read more of a long text to better use. It needs a measurement first; until then the start of a text is a rule that a person can follow: put what matters first.
  - *Sources of an account that many campaigns share.* A saved audience holds what is known about buyers for longer than one campaign (ADR-055).
- **Consequences.**
  - Sources go to the provider of the model with the next run, like the brief. The plan says who that is, before it is approved.
  - The assistant does not read them. It is told only that they changed.
  - The offline demo quotes the first line of up to three sources in its findings, marked as simulated, so the way from a source to a finding can be seen without a model.
  - Whether the texts get better is not measured. `evals/compare_sources.py` compares them with and without a source, in at most 40 calls.

## ADR-072 A model suggests the type of a campaign, and a person chooses it

- **Context.** The first question of a new campaign is its type, and there are ten. The model planner (ADR-002) can propose one from a brief, but only the command line used it. The rule-based planner cannot help here: it does not read the brief.
- **Decision.**
  - The page of the brief has the button "Suggest a type". The answer is a type, the optional steps that the brief does not need, and the reason in the words of the model. It changes nothing until a person presses "Use this", and the steps can be switched on again in the plan.
  - The planner is an agent of the library now. The command line and the app use the same prompt, with a version like every other. It is told which workflows there are and which of their steps are optional. A step with a condition is not offered, because the workflow leaves it out itself, for example the emails of a campaign without that channel.
  - A suggestion is a run with one step, like a brand draft (ADR-055). So it is counted, has the limits of every start of work, and is in the list of runs. It usually costs one call, and a second one if the first answer cannot be read; its limit is three.
  - The run goes on when the page is closed. The page keeps the suggestion only while it is open, so after a reload it does not find it again, and another click is another run. "Try again" is another run too: a suggestion that waits for a limit of the provider stays paused in the list of runs.
  - The brief must be complete, by the rule of the plan. Half a brief would cost a call and give a guess.
  - Code looks up what the model names in what it was offered. A type that is not there is no suggestion, and the answer says so; nothing is put in its place. A step that does not exist or is not optional is left out of the answer. The command line does fall back to the rules, because it has to run something, and the plan says so.
  - A suggestion belongs to the words it was made from. After a change of the brief the page does not show it any more.
  - The offline demo does not read the brief. A type from it would look like advice, also with a label, so the API gives none and the page has no button.
- **Rejected.**
  - *A suggestion that comes by itself when the brief is complete.* It would use a call of the free allowance that nobody asked for.
  - *Choosing the type for the person.* A wrong type costs about 18 calls, and only the person knows which texts they need.
  - *A rule in code, for example by channel.* Channels do not say if someone needs a landing page or a full campaign.
- **Consequences.**
  - `campaign-forge plan` and `execute auto` do not propose a workflow any more that needs more than a brief, such as `content-repurpose`. It could not have started.
  - How often the suggestion is good was not measured. That needs briefs with a type that a person chose.

## ADR-073 A small team shares one workspace, with roles and a password for each person

- **Context.** Everything stored has two columns that say whose it is, `org_id` and `user_id`: `local`/`local` for the user of this computer, `api`/`key-...` for each API key. A team could only pass one key around, so nobody knew who approved a text, and everybody could send it.
- **Decision, what a workspace is.** A workspace is the data of one scope, as it was. The columns keep their meaning, and no stored row, file or query changes. A person is something new beside it: the table `members` (migration 12) says which workspace somebody belongs to, and with which role.
  - The first owner is made for the data that is there, so the owner sees all of it. The user of the computer, the command line and the API key go on working on the same data.
  - `Scope` got a third field, `person`: the name of the member who acts. It says nothing about whose data it is, so it takes no part in a comparison and is not in a stored run. Everything that logs a change has a scope already, so an entry cannot forget the name.
  - Shared: campaigns, texts, facts, sources, brands, audiences, results, runs, deliveries, custom workflows, and the conversation with the assistant, which belongs to the campaign. Personal: the password and the sessions.
- **Decision, roles.** Each role can do what the one before it can.

  | Role | Can also |
  | --- | --- |
  | Viewer | read everything, and download it |
  | Editor | write, generate, import, ask the assistant, archive |
  | Approver | approve a text or a waiting step, change the status of a campaign, send a text |
  | Owner | delete a campaign for good, manage the members |

  - The user of the computer can do everything: whoever starts the server can also read the file. An API key can do what it could before, which is everything except managing members. A person who leaves should not have been able to make a second account with the team's key.
- **Decision, one place for permissions.** `api/permissions.py` has a table with every endpoint of `/api/v1` and `/api/v2` and what it needs. One dependency of the whole application reads it, by the route that really answers. An endpoint without a line is refused for everybody, and a test names it. The gate reads from the same table which endpoints are open to somebody who is not signed in.
  - The role is read from the database with every request, so a change or a removal counts at once, also for a page that is open.
  - `GET /session` says what the caller may do. The campaign app does not offer the rest, and says in the place where somebody would look for it who can. This is a help, not a check: when the server refuses something, the page asks again what its user may do.
- **Decision, signing in.**
  - `campaign-forge members add-owner NAME EMAIL` prints a link. The link opens a page where the person chooses a password. An owner makes the links for the others in the settings, and passes them on. The app sends no email.
  - A forgotten password is the same link again. A link works once and for three days. Only its hash is stored, and a new link ends the one before. The token stands behind the `#`, so no server and no log gets it with the address.
  - The password has at least 15 characters, and only a few repeated characters or the own address are refused: this is what OWASP and NIST say for a password without a second factor. It is stored with scrypt (N=2^15, r=8, p=3, 32 MiB), which OWASP lists as equal to its first choice of 128 MiB, and which a small server can afford. The parameters are in the hash. Two are computed at a time, outside of the event loop. Eight more wait, and the next one is told to come back (503), so a crowd fills neither the memory nor the threads.
  - A wrong password and an unknown address get the same answer after the same work.
  - Every sign-in opens a new session and ends the one that the browser had. A new password and a removal end all sessions of the person.
  - The session is the one of ADR-043, with the same cookie, header and lifetime. Behind HTTPS the cookie is `Secure`; on `http://127.0.0.1` it is not, so that signing in works there too. It does not depend on an API key: a team goes on when its key is replaced.
- **Decision, attempts.** At most 10 for one address of a person in 15 minutes, whether it exists or not, and 20 a minute from one address of a client. Whoever knows an address can use the first limit up, so it must not lock anybody out for good: the wait ends by itself, open sessions go on, and a new link works all the time. The only owner gets one from `campaign-forge members link`, or from whoever starts `campaign-forge serve`. The address of the client is the one that uvicorn found. It believes a proxy only if `FORWARDED_ALLOW_IPS` names it, so a made-up header changes nothing.
- **Decision, people.**
  - The last owner who can sign in cannot be removed or get another role. Who has the computer can always make another owner.
  - An approval, the decision about a step that waits, an entry of the log, a version that somebody saved, a question to the assistant and a delivery to the webhook, Buffer or Brevo say who it was, by the name at that time. What the program does by itself has no name, nor has what a key or the user of the computer does.
  - A removed person is deleted with the address, the password, the links and the sessions. The name stays where the log and the texts have it.
  - Two people on one text are handled as two browsers were: a save names the version that it started from, and the second one gets a conflict that shows both. It now says who was first.
  - Names go to no model and to no other service.
- **Decision, a team is one user of the server,** as a key is, together with the key of the same campaigns.
  - Its members share the limits that protect something of the whole server: the starts of work for a model, the requests to Google Analytics, Buffer and Brevo for results, the websites that are read at once, and the list of 1,000 deliveries. So a team does not get a larger share with every member. Only the requests in a minute are counted for each member: this limit stops a page or a program that asks too often, and it should not stop the colleagues.
  - What one member asked for belongs to all of them: the numbers of a service that wait to be saved, a draft of a brand, and a suggested type.
  - The keys of Buffer, Brevo and Google Analytics belong to the server. What such an account says about others is for the user of the computer: the names of other campaigns in the property of Google. A team on the same campaigns sees them too, as long as nobody else can use the server. Folders of the server are for the user of the computer only.
  - A key or a team has the server alone if there is no other one. The user of the computer does not count as another one, because a single key or team is theirs. As in ADR-070 and ADR-075, it then sees the address of the server in an answer of Brevo, because somebody has to allow this address there, and it can use all requests that the server may send to Buffer in a day. A team usually begins on a server that runs already, so this is looked up every time (`Tenants` in `services/members.py`).
- **Without members nothing changes.** There is no form for a password, no list of members on a server with a key and no name anywhere, until the first link was made. `campaign-forge serve` prints its link as before, also after that.
- **Rejected.**
  - *`org_id` for the workspace and `user_id` for the author.* It reads well, but `user_id` is part of the primary keys of brands and workflows, of the folders of the runs, and of every query. All released tables would have to be written again, and one query that still limits by the author would hide a colleague's work, or show a stranger's.
  - *The id of the member in the log.* It needs the row of a person who left, or shows a number instead of a name.
  - *A table of workspaces.* It would hold a name and nothing else.
  - *One person in several workspaces.* The sign-in would have to ask which one. An address belongs to one member on a server.
  - *A permission in the code of each endpoint.* A forgotten line would be an open door, and nobody could read the rules in one place.
  - *A switch in the settings.* The first owner is the switch. A setting without an owner would lock everybody out.
- **Consequences.**
  - An owner of another workspace on the same server learns that an address is taken when inviting it.
  - Somebody who knows a person's address can keep this person from signing in for as long as they go on. A new link is the way around it.
  - Two people can have the same name one after the other, and the log does not tell them apart.
  - A backup has the members, but no passwords and no links. After a restore, everybody needs a new link.
  - A version before this one refuses the file, as with every migration. The copy from before the upgrade opens there.

## ADR-074 Results can come from a service, after a look at them; the first is Google Analytics

- **Context.** Results came only from CSV files (ADR-056). Campaign Forge makes links whose tags name the campaign, the text and its version (ADR-057), and Google Analytics already counts who comes through them. To bring these counts back, a person had to build a report with the right columns, save it and import it, again and again. Such a report also says nothing about how sure its numbers are.
- **Decision, for every service.**
  - It goes the way of a file: ask, look, accept. The preview says what would be saved, what would be replaced, what is left out and why, and what limits the numbers. Nothing is asked by itself and nothing runs on a schedule.
  - A service is a `ResultSource` with a name, a check of its settings, and one method that finds the numbers of a campaign for a period. The preview, the acceptance, the storage and the page are the same for all (`services/results_sources.py`). The next service is a second class and not a second system.
  - **What is saved is what was seen.** The preview has a fingerprint of its numbers, and saving needs it. The answer is held for 15 minutes, so accepting does not ask again. If it is gone, the service is asked once more, and other numbers are refused with 409.
  - **One tenant can ask 30 times an hour, and the whole server 100 times.** The quota of a service belongs to all who use the server: Google takes 120 requests an hour whose answer can fall under thresholds. A question counts when the service is asked. An answer that is held does not count, and neither do days or settings that cannot be used. A long answer or a second attempt takes more requests than one, which this does not count.
  - A server without settings for a service shows nothing of it on the page Results. Settings has one sentence.
- **Decision, what counts.**
  - Visits and key events are measures of their own. What a channel counts and what a website counts are two views of the same people. So they stand side by side, in columns and in a table of their own, and no sum contains both.
  - **An answer counts for all its days.** A file says nothing about a channel that is not in it. A service was asked for the whole period, so no row means no visit, unless a limit says that something is missing for that day. For each day, only the newest answer that covers it counts. An older one whose days are all covered is deleted when the new one is saved, or daily use would fill the list.
  - **The same numbers are refused only while they count.** ADR-056 refuses the same rows a second time. But if a newer import took the place of some of them, the page has other numbers than the ones that come back. So they are saved, and their older copy is deleted. This holds for files too. An answer with the same visits and other limits is not the same one: what was not final before can be final now.
  - A visit counts if its link has the name of this campaign in `utm_campaign` and a text of it in `utm_content`. All other visits with that name are counted in the preview, with the reason.
  - **A campaign that got a new name** has links with the old one. So a person can add names, and the import keeps them for the next time. A name is asked for in the form that links have, so `(not set)` is a name and not Google's word for a link without one.
  - **Two campaigns whose names give the same `utm_campaign`** cannot be told apart. The preview names the other one if it belongs to the same tenant, also if only one of its imports was asked for with that name. It does not look at other tenants, because that would tell one what another works on. So if others can use the server, every preview says that links of somebody else can be in the numbers.
  - What limits the numbers (a sample, thresholds, the row "(other)", missing days, days that are not final) is saved with them and stays on the page as long as they count. Except for a sample, such a limit means that the real number can be higher. So the counted one can reach a goal, but it does not decide that a goal was missed, as with a channel that does not report a number (ADR-056).
- **Decision, Google Analytics.**
  - One report of the Data API: `date`, `sessionManualCampaignName` and `sessionManualAdContent`, with `sessions` and `keyEvents`. The names are from the documentation and not guessed. It filters by the campaign, so it takes a few tokens of the quota.
  - `sessionKeyEventRate` is not asked for. The documentation does not say whether it is a share or a percentage, and it cannot be added up over days. The page divides key events by visits instead. That can be above 1, so it is called "Key events per visit" and not a rate.
  - **A service account with the role Viewer**, from the optional package `google-auth`. It signs, and nothing else: the two requests go through the app's own client to two fixed hosts, with the checks of ADR-064.
  - The settings have the number of the property and the path of the key file. The key is read when it is needed, and is in no table, answer, message or log.
  - **Numbers are taken from a whole answer only.** A long one comes in pages. If the number of rows differs between two of them, or a link is there twice for a day, the pages do not belong together and the answer is refused. If the time zone of the property is unknown, a day ends where it ends last (UTC-12), so that no day is called final too early.
  - The property belongs to the server and not to one user. The names of other campaigns in it are shown to the user of the computer, and to a team on the same campaigns if nobody else can use the server (ADR-073).
- **Rejected.**
  - *The client library `google-analytics-data`.* It brings gRPC and Protocol Buffers for one request with a JSON body.
  - *Signing in with the Google account of the person.* It needs a registered app with a secret, a page that Google sends people back to, and a stored token that opens everything the person can see in Analytics.
  - *Adding visits to clicks, or taking key events as conversions.* The sum would count people twice.
  - *Asking every night.* The program would act without a person, and a wrong setting would be noticed late.
- **Consequences.**
  - **It was tested against a stand-in for Google** that filters, sorts and pages as the documentation describes, and not yet with a real property. Names, limits and messages are from the documentation as read on 2026-12-30.
  - Everyone with an API key, and everyone in a team who may edit, can ask for the visits of any campaign name in the property. The documentation says to set it up only if all of them may.
  - Google gets the period and the names in `utm_campaign`.
  - `google-auth` brings `cryptography`, `cffi`, `pycparser`, `pyasn1` and `pyasn1-modules`. It is an extra (`[google]`), in the Docker image, and in the audit of dependencies.
  - Migration 10 adds the table of visits, and three columns to the imports: where they are from, the limits, and the names that were asked for.
  - The comparison of two texts by key events treats every visit as having one or none. The page says so, and compares nothing if there are more key events than visits.

## ADR-075 Buffer and Brevo give the totals of what was sent there (changes one rule of ADR-074)

- **Context.** A campaign can hand its posts to Buffer and its emails to Brevo (ADR-070), and then learned nothing more about them. Both services count what becomes of a post or an email. To see these numbers on the page Results, a person had to write a file by hand and name every text in it.
- **Decision, what is asked.**
  - **It goes the way of ADR-074:** ask, look, accept, with a fingerprint. A question has no days, because both services give the total of a post since it went out and not what it did in a period.
  - **Only what this campaign sent from here**, by the ids that the services gave then. They come from the deliveries of the campaign, within the scope of the caller, and never from the request. All tenants of a server share the two accounts, so an id in the request would show one of them the numbers of another.
  - **Up to 30 posts of Buffer in one request**, which is the most it takes. A limit of Buffer is 1,000 requests in 30 days for a channel, and one request for each post of a calendar, asked for every day, would use up most of it.
  - **An answer is whole, or it is none.** A part of it would look like posts without numbers. So a post that Buffer does not have needs care: the field `post` cannot be empty, and one that is missing empties the answer about all of them.
    - If the error names the post, the others are asked for again without it, at most three times for one answer. If it names none, there is no answer. The path in an error is in the specification of GraphQL, but not in the documents of Buffer.
    - After the first missing post, the accounts in Buffer are read once, and the posts of an account that somebody removed are left out together. Otherwise each of them would need a repeat of its own, and the documents do not say what Buffer answers for them.
    - What Buffer does not have is remembered for 24 hours, by its id and in memory. Deleting a draft is how a person says no, and one question finds four of them at most. So a campaign with five deleted drafts gets its numbers with the second question, and the message of the first says so.
  - **An email of Brevo counts only if it was made within a day of the request that made it.** The ids of Brevo are small numbers, and after a change of the account the same one can be another email.
- **Decision, what is a number.**
  - A post or an email gives one row: its total, on the day it went out, with the network it went to as the channel, and the tag of its text. The day is in UTC, because both services write their times so, and it is then the same for everyone.
  - **Impressions and clicks, and nothing else.** For Buffer, `impressions` is "How many times your post was shown on screen" and `clicks` "How many times people clicked on your post". That is what the page means by these words. Views, reach, reactions and the rest mean something else, and no measure was added for them.
  - **An email has clicks and no impressions.** `clickers` is the "Number of total clicks for the campaign". Brevo also says how many emails were delivered and opened. A delivered email is not one that somebody saw, and programs open emails too.
  - **A 0 of Buffer is not always a number.** "When the network leaves a value out of its report, the metric is still in the array with a `value` of `0`." So 0 impressions is never one: who clicked has seen the post, and a post with neither is left out. 0 clicks is one only if another post of the same account has clicks in the same answer, because that shows that they are reported for it. Another account at the same network shows nothing.
  - Everything without a number is named in the preview with its reason, and none of it becomes a 0: a draft, a post that waits, one that Buffer only reminded a person of, one that is out and not counted yet, and one that is gone.
- **Decision, how it counts beside the rest.**
  - **The newest total of a text in a channel takes the place of all earlier ones from the same service**, whatever their day. A file counts by day and channel instead. With that rule a newer answer without one post of a day would drop it, and a post whose day changed would count twice.
  - A text that went out twice in one channel has a row for each post, and they are added. A saved row does not say which of the two it is. So if a newer answer has only one of them, the number of the other goes, and the preview names it.
  - A post without a new number keeps its last one, also after it was deleted at the service.
  - **A file and a service never replace each other.** A file can have the same posts or others of the channel, such as ads, and only a person knows which. By day and channel, the total of one post would have hidden the ads of its day. So both count. Both previews and the page say where they have a channel or a text in common, and the preview of a service lists the channels of the files, because a file can call the same channel something else.
  - A total of the campaign needs the number of every row, as in ADR-056, and neither service reports conversions, spend or revenue. The preview says which totals will be empty. A goal can still be reached by the part that is known, and is not missed by it.
- **Decision, limits.**
  - **Each service has limits of its own, and they count requests**, because one answer can take several. This changes one rule of ADR-074: its 30 and 100 questions an hour are now the limits of Google alone.
  - Buffer: 10 an hour for a key, and 30 in 24 hours for the server. A counter in memory cannot hold for 30 days, but 30 days with 30 requests are 900. Where several keys share the server, one key also has only 15 in 24 hours, because with 10 an hour alone, three hours of one key would be the day of all. A team counts as a key does (ADR-073). Brevo: 30 an hour for a key and 60 for the server, of the 100 that Brevo takes.
  - One answer is about the newest 60 posts or 20 emails, and the preview says how many older ones there are.
  - After a failure that can pass, a request is made again, at most twice for one answer. Reading changes nothing at the service, so a repeat does no harm. No request leaves after a minute, because a person waits for the answer.
- **Rejected.**
  - *The id of the post in each row.* It would tell two posts of one text apart, and it needs a migration. That a text goes out twice in one channel is rare, and the preview says what happens then.
  - *Asking for each post alone when one is missing.* It takes one request for each of up to 60 posts.
  - *The sums that Buffer has for a channel and a period.* They contain posts that are not of this campaign.
  - *The clicks of an email by reader* (`uniqueClicks`). A file and Buffer count every click.
  - *Asking every night*, for the reasons of ADR-074.
- **Consequences.**
  - **It was tested against stand-ins. No published post and no sent email of a real account has been read yet.** On 2026-12-30 the real accounts had one draft each. [RESULTS.md](RESULTS.md#what-nobody-has-seen-yet) lists what the documents leave open.
  - `services/results_sources.py` keeps what all services share, `services/results_ga4.py` has what is about visits, and `services/results_posts.py` what is about totals. A reader for each service (`results_buffer.py`, `results_brevo.py`) says what it knows about each post.
  - No migration. The rule for what counts is one query with a part for files and a part for services. In a measurement with 200,000 rows of files and 30 answers of 60 rows, the sums took 0.13 seconds, and 0.15 with the rule for files alone. Two ways to write one rule for both took 1.3 and 1.9 seconds.
  - A 0 that a network left out for one post, while it reports the clicks of others of the account, is taken as a number. Nobody can see the difference.
  - Posts that Buffer has but does not show to the key are not remembered. With more than three of them there is no answer, and the message names the permissions of the key.
  - A restart forgets which posts are gone, and what was counted for the limits.
  - What is not in the list of deliveries cannot be asked for: a copy that somebody made in Buffer or Brevo, and what left the list because it was full (ADR-070).

## ADR-076 One app: the campaign app stays, the Streamlit app goes (changes one rule of ADR-044)

- **Context.**
  - The project had two apps. The Streamlit app was the first: it called the core in its own process (ADR-006), had the 16 pages of the project brief (ADR-018, ADR-033), and was the public demo, with model calls on the owner's key or on a visitor's (ADR-037, ADR-038). The campaign app in React came later, because an editor with versions works against a script that runs again on every interaction (ADR-044).
  - ADR-044 kept the Streamlit app for three things: the public demo, the Run Inspector and the Evaluation Lab. Two of them are in the campaign app now. Its page Runs shows every run in detail and takes the decision about a step that waits (ADR-063). Its preview shows the app to anybody, without a server and without a key (ADR-068).
  - The hosted demo held the owner's Groq key in an app that anybody could open. Its caps were counted in the memory of one process, and a restart forgot them (ADR-037). After every release somebody had to reboot it by hand.
  - Streamlit brought Pillow, and the audit in CI accepted an advisory against it that has no fixed release (`GHSA-rr9w-vmjp-9cg9`). It also brought numpy, pandas and pyarrow, which nothing else here needs.
  - Features for runs existed in both apps, each with its own pages, tests and documents.
- **Decision.**
  - There is one app: the campaign app, served by FastAPI (`campaign-forge serve`, or the Docker image). The command line and the API stay as they are.
  - The Streamlit app goes, with everything that was there only for it: `app/`, `.streamlit/`, the module `campaign_forge.ui`, the extra `ui`, the live mode with its caps (`services/live.py`, `RunSlots`, `LiveQuotaError`), and the settings `CF_UI_MODE` and `CF_LIVE_*`.
  - The only public demo is the preview. No public instance holds a key.
  - **What goes with it:**
    - A page where a visitor runs a workflow without installing anything. The preview shows a recorded campaign and generates nothing.
    - The graphical workflow builder. A custom workflow is a JSON file: `campaign-forge workflows validate` checks it, `campaign-forge execute` runs it, and the API stores it.
    - The page of the Evaluation Lab. `campaign-forge bench` runs the same service.
    - The download of a single run as Markdown, JSON or HTML. `campaign-forge runs show --json` and the API give its record, and a campaign downloads as before.
    - The page with the notes and the history of the memory. The command line has all of it: `campaign-forge memory note`, `list` and `search`, and `memory delete` for one note or one entry, which was a button on that page.
  - **What stays of the decisions about the Streamlit app.** Reasoning blocks are removed from a provider's answer before it is parsed or stored, and model text becomes HTML without raw HTML (ADR-033). Every recorded message is redacted, and `isolated_settings` builds settings that read nothing from the environment (ADR-037). The public demo stores nothing of a visitor on a server, because the preview has none (ADR-008). Groq stays the default provider (ADR-019).
- **Deviation.** The project brief lists the pages of the Streamlit app (ADR-018). **Accepted by the owner on 2026-12-30** (instruction to keep one app if two are not needed, and to choose the one that is).
- **Consequences.**
  - A breaking change, released as 3.0.0. An environment that still sets `CF_UI_MODE` or a `CF_LIVE_*` setting starts as before, because settings that the program does not know are ignored.
  - ADR-006, ADR-018, ADR-033, ADR-037 and ADR-038 are superseded. Of ADR-044 one rule changes: the Streamlit app does not stay.
  - The audit in CI accepts no advisory.
  - A test fails when anything in the package imports `streamlit`.
  - A release has no step for a demo. The preview changes when somebody starts its workflow.
  - The fonts of the campaign app were in the folder of the Streamlit app. They are in `web/src/fonts/`.

## ADR-077 A refusal names the member who was first, and stored words of a service have no address (changes one rule each of ADR-070 and ADR-073)

- **Context.**
  - In a team (ADR-073), nothing is overwritten and nothing is sent twice by accident: the second person gets a refusal. Three of these refusals did not say who the first person was.
    - A post or an email that a colleague had sent to Buffer or Brevo already was refused with "Nothing was sent a second time", without the name.
    - A save of a fact, a source, an audience or a brand that a colleague had changed first was refused without the name.
    - A save of a campaign took the name from the newest entry of the history about the brief or the status. That was the wrong member after a change to a source or to the saved audience alone, and nobody when the first run of a draft was started after the change.
  - What Buffer or Brevo answer is stored with a failed delivery and in the history. ADR-070 leaves an IP address in these words on a server with at most one API key, because Brevo names the address of the server, and ADR-073 counts a team as a key. Whether somebody has the server alone was decided when the words were stored, and not when they were read. A key or a team that was added later could read the address there.
- **Decision.**
  - **Who changed it is on the row.** A campaign, a fact, a source, an audience and a brand have a column `changed_by` with the name of the member whose change gave them their revision. Every such change writes it in the transaction that checks the revision, and the refusal reads it from the same row. A change by an API key or by the user of the computer empties it, because they have no name. What the program does by itself, such as the status of a run, leaves it alone. A copy has the name of the member who made the copy.
  - The four tables of the campaigns get the column with migration 13. The brands are a table of the memory store, which a file can have without the campaign tables. That store adds the column itself when it opens an older file, and keeps the version of its schema: an older version of the program reads and writes these brands as before. What such a version writes has no name. Beside the name, the store keeps the time of the change that the name belongs to, and a name counts only while the brand has that time.
  - **Who sent it is on the delivery already** (`sent_by`, ADR-073). The refusal of a second post or email reads the delivery in the workspace of the person who asks, and says "<name> sent it".
  - **The name is in the message of the refusal, and nowhere else.** No model of the API has a field for it. The app shows the message of the server in the notice of the form, as the page of a campaign did before. The message says who was first and not what the row is now: the form shows that from the row itself, which can have changed again.
  - **What is stored of the words of a service has no IP address**, whoever uses the server at that moment: the sender asks with clients that put `[address]` in its place. An answer that is not stored still shows the address to somebody who has the server alone, such as the dialog that reads the channels or the senders. This changes one rule of ADR-070 and of ADR-073: there, the stored words kept the address too.
- **Consequences.**
  - The first start with an existing database writes a copy of the file and adds the columns (migration 13). An older version cannot open the file afterwards, only the copy. The memory store adds its column without a copy: nothing is rewritten, and no version of the program is locked out.
  - A name stays on a row until the next change to it, also after the member was removed, like the names in the history (ADR-073). It goes to no model provider and to no other service.
  - A row that an earlier version wrote has no name before its next change, and the refusal names nobody until then. Words of a service that an earlier version stored keep an address that they have.
  - Other refusals still name nobody: a request to the model for a change to a text that got a newer version in the meantime, and a fact or a source that was removed in the meantime (404).
  - `tests/test_members.py` and `tests/test_memory.py` cover the names, `tests/test_team_services.py` covers the stored words, and the component tests of the four forms cover the notice.

## ADR-078 One computer can open the app with Tailscale Funnel; the limits count an IPv6 network, and the server can say "HTTPS only"

- **Context.**
  - A team needs the server where everybody can reach it (ADR-073). That meant a server, a domain and a proxy with a certificate. The free hosts that could run the server ask for a card, pause it, or delete its disk ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md#hosting)).
  - Tailscale Funnel gives a program on a computer a public HTTPS address, in the free plan and without a domain. A test on 2026-12-31 with version 3.0.0 measured what Funnel does and what it leaves to the server ([DEPLOYMENT.md](DEPLOYMENT.md#online-from-your-computer)). It sets the address of the client and replaces what a client sends in its place, and it answers plain HTTP with a redirect. Two things were open:
    - Funnel sends no `Strict-Transport-Security` and cannot add a header. The server left this header to the proxy on purpose, because it binds the whole host name.
    - Funnel passes on the IPv6 address of a client. The limits on wrong API keys and on attempts to sign in counted a whole address. A client has at least a /64 network and chooses the other half of its address itself: 30 attempts from 30 addresses of one network were all let through, where the limit is 20 a minute.
- **Decision.**
  - Funnel is a documented way to run a team from one computer. Nothing in the program knows Tailscale, and nothing depends on it.
  - A limit by client address counts an IPv6 address by its /64 network, and an IPv4 address that is written as IPv6 as that IPv4 address. An IPv4 address counts as before.
  - `CF_API_HSTS_SECONDS` is 0 by default: the header stays the duty of the proxy. With a number, of at most two years, the server adds `Strict-Transport-Security: max-age=<number>` to answers to requests that came over HTTPS, as a proxy that is believed says. It names no subdomains and asks for no preload list.
  - Postgres is not built now. It was planned only for a host in the cloud that has no disk, and it comes back if a team outgrows one computer.
- **Consequences.**
  - The address answers only while the computer is on. A request took 0.5 to 1.1 seconds in the test. Funnel is in beta, its bandwidth limit has no stated number, and the free plan is for non-commercial use. A team that needs more takes a server and a proxy, as before.
  - The name of the device is in a public certificate log for good, and scanners came within minutes of the certificate. The document says so before the first step.
  - People in one IPv6 network share the limit of a minute, as people behind one IPv4 address did before. Somebody with a larger network than a /64 still has many of them: the limit of attempts for one account and the cap on passwords that are compared at once do not depend on the address (ADR-073).
  - The header binds other programs under the same host name too. This is why it stays off unless somebody sets it.
  - A client still chooses `Host` and `X-Real-IP` behind Funnel. The server reads neither.
  - `tests/test_api_gate.py` and `tests/test_api_members.py` cover the network, `tests/test_security_headers.py` covers the header.

## ADR-079 A request to a model waits for its turn in the minute of the provider

- **Context.**
  - The free tier of Google takes 15 requests a minute for a Flash-Lite model and 5 for a Flash model, counted per model and project ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)). A full campaign makes 16 model calls or more in about two minutes, and each request that is repeated after an HTTP 503 counts too.
  - On 2026-12-31 a live campaign got an HTTP 429 whose message named the limit of 15. The request was sent again after the 47 seconds that Google asked for, and the run finished. But the request had used one of its tries, and the wait was the same as if it had not been sent.
  - The measuring scripts send 12 requests a minute at most (`evals/live.py`). The app sent as fast as the workflow allowed.
- **Decision.**
  - A provider profile names the requests a minute that the free tier takes, by model. A provider remembers when its last requests to each model started. One more than the limit within 65 seconds waits for its turn before it is sent. Every try is a request.
  - A request takes its turn at the moment it is sent, with a slot of the provider in hand. One that took its turn first and then waited for a slot would start later than its turn says, and the requests of the next minute could follow it too closely. The slot is free while a request waits for its turn.
  - It is 65 seconds and not 60: a request takes a moment to arrive, and the minute of the provider starts at another second than the one here.
  - Only Gemini has numbers. They were read in its console and confirmed by the refusal. A provider without a number sends at once, as before. Groq keeps its limit of one request in flight, which is about output tokens and not about requests.
  - `CF_PROVIDER_REQUESTS_PER_MINUTE` replaces the number for a provider, for a paid tier, and `0` switches the wait off. The router and the compatibility client `LLMClient` both read it. The measuring scripts switch it off, because their own gate is slower and also counts their requests.
- **Consequences.**
  - A step can wait up to about a minute for its turn, and longer if many requests wait at once. The wait is part of the step: it counts for the time limit of the run, and a cancel takes effect after it. The log says how long each request waits.
  - The count is that of one server process. A second server or a script with the same key is not counted, so Google can still refuse a request. It is then tried again, as before.
  - `tests/test_pace.py` covers the turns, `tests/test_providers.py` the provider, and `tests/test_router.py` the setting.

## ADR-080 An owner can delete the record of a run that no campaign has (adds a rule to ADR-073)

- **Context.**
  - The record of a campaign's run is deleted with the campaign. A run without a campaign had no such moment: a suggested type, which is asked for before the campaign exists (ADR-072), a drafted brand, and a run of the command line or of API v1. Its record stayed in the list of runs for good, and nothing in the app could remove it.
  - On 2026-12-31 a test campaign was deleted, and the run that had suggested its type was still listed.
- **Decision.**
  - `DELETE /api/v2/runs/{id}` deletes the record of a run and its entry in the history, if the run belongs to no campaign and is not executing. The page of the run offers it and asks first.
  - It needs the permission `delete`, which an owner, the user of the computer and an API key have. The record says what a model was asked and what that cost, and it does not come back.
  - The record of a campaign's run cannot be deleted alone (409). The texts of the campaign name the run that wrote them, and a text reads the score of its critic from that record (ADR-081).
- **Consequences.**
  - A suggestion or a drafted brand whose record is deleted answers 404 from then on. Both are read while their page is open, and not later.
  - A run that the command line executes is not known to the server: only a server takes the lock of a run (ADR-052). Its record can be deleted meanwhile, and the command line saves it again with its next step. The question before the deletion says so.
  - A run that failed before its first checkpoint has no record, only its error in the server. The deletion removes that too.
  - There is no delete of many runs at once.
  - `tests/test_run_views.py` covers these cases and the other tenant, `tests/test_permissions.py` the roles.

## ADR-081 The doubts of the critic are shown where a text is approved, and they block nothing

- **Context.**
  - The critic gives the main texts a score (ADR-059). Below the limit of its step, the writer revises the text once, and the better version is kept. Each version keeps whether the score reached the limit (ADR-067). Only the report on what people kept used that. The score itself was on the page of the run.
  - On 2026-12-31 the ads of a live campaign scored 0.60 with a limit of 0.70, also after the revision. The list of texts, the page of the text and the launch check did not say so. A person who approved the ads had to open the run to learn it.
- **Decision.**
  - The list of texts marks a text whose newest version the critic had doubts about. Where the version is approved, the page names the score and the limit and links to the review in the run. The API has `critic_passed` with each text of a campaign and `critic` with a text.
  - It is not a rule of the launch check, and a text can be approved all the same. The critic is a model, and the report on what people kept counts how often its verdict was theirs. The person decides.
  - A version that a person wrote has no verdict, because no critic read it.
- **Consequences.**
  - The verdict is stored with the version. The score and the link come from the record of the run: without a readable record, the page says only that the score was below the limit.
  - The database does not change.
  - `tests/test_critic_note.py` covers the server, `web/src/components/TextReview.test.tsx` the page and the list.

## ADR-082 The command line takes the lock of a run too (changes one rule each of ADR-063 and ADR-080)

- **Context.**
  - A server holds a lock on a file while it executes a run, so every other server sees that the run is going on (ADR-052). The command line held none. A server could not tell a run that a command worked on from one whose program had died.
  - The app therefore called such a run "Interrupted, or runs elsewhere" and asked the person before it resumed one (ADR-063). Since ADR-080 its record could be deleted as well.
  - Measured with a scripted provider, while `execute` worked on a run of 4 model calls: a resume in the app was accepted and the run took 7 calls. A cancel was accepted, and the run completed all the same. A deletion was accepted, and the command wrote the record again with its next step.
  - It also went wrong the other way round: `runs resume`, `runs approve` and `runs cancel` changed the record of a run that a server was executing.
- **Decision.**
  - `execute`, `runs resume`, `runs approve`, `runs cancel` and a live `bench` hold the lock of a run as long as they work on it, also while `--auto-resume` waits for the provider. If another program holds it, the command changes nothing and exits with `1`.
  - A command looks for the run before it takes the lock, because what somebody typed is no name for a file.
  - "Interrupted" now has one meaning: the program that executed the run has stopped. The name "Interrupted, or runs elsewhere" and the question before a resume are gone, because the answer is known.
  - If the lock cannot be made, for example without the right to its folder, the command goes on and logs a warning. That run is not protected: a server that can write there still sees it as interrupted. A problem with the memory database never failed a run of the command line, and this keeps it so.
- **Consequences.**
  - The app shows a run of the command line as running, also while it waits for the provider, with the steps that are done, and can neither resume, cancel nor delete it until the command ends. It is stopped where it was started.
  - `restore` refuses while a command executes a run, as it did for a server.
  - A Python program that calls `WorkflowEngine` itself takes no lock, and neither does a command of an earlier version.
  - The commands `run` and `batch` and an offline `bench` keep their runs in memory, so they need none.
  - `tests/test_cli_engine.py` covers both directions and the benchmark, `tests/test_run_locks.py` the lock.
