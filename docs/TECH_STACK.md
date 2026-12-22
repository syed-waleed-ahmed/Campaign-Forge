# Technology Stack

This document lists the v1.1.0 stack that 2.0 started from and the 2.0 stack. It also
justifies every new dependency before it is added, as the project brief requires.

Dependency policy (ADR-007):

- The **core package stays light.** Everything heavy sits behind an optional extra.
- **Each new dependency** is approved here and recorded in [DECISIONS.md](DECISIONS.md).
  The record states why the dependency is needed, its licence, whether an existing
  dependency could do the job, and what it costs to maintain.

## 1. Starting point (v1.1.0, measured 2026-11-10)

| Layer | Technology | Installed version | Licence |
| --- | --- | --- | --- |
| Language | Python | 3.10.11 (CI: 3.10, 3.11, 3.12) | PSF |
| LLM transport | `openai` SDK, used as a generic OpenAI-compatible client | 2.44.0 | Apache-2.0 |
| Validation and models | `pydantic` | 2.13.4 | MIT |
| Configuration | `pydantic-settings` | 2.14.2 | MIT |
| Retries | `tenacity` | 9.1.4 | Apache-2.0 |
| Terminal output and logging | `rich` | 15.0.0 | MIT |
| HTTP (transitive, via `openai`) | `httpx` | 0.28.1 | BSD-3-Clause |
| Lint and format (dev) | `ruff` | - | MIT |
| Types (dev) | `mypy --strict` + the pydantic plugin | - | MIT |
| Tests (dev) | `pytest`, `pytest-cov` | - | MIT |
| CI | GitHub Actions | - | free for public repositories |
| Packaging | setuptools, `src/` layout, single-sourced version | - | MIT |

## 2. The 2.0 stack

| Concern | Choice | Extra | Introduced | Status |
| --- | --- | --- | --- | --- |
| LLM providers | One `OpenAICompatibleProvider` (existing `openai` SDK) with vendor profiles: Groq, Gemini, Mistral, Cloudflare Workers AI | core | S1 | **Implemented** |
| Deterministic test and demo provider | `FakeProvider` (own code) | core | S1 | **Implemented** |
| Orchestration | Own engine: declarative DAG, thread pool, budgets | core | S2 | **Implemented** |
| Workflow definitions | JSON (stdlib) + Python templates | core | S2 | **Implemented** |
| Checkpoints (zero-dependency) | JSON files (stdlib) | core | S2 | **Implemented** |
| HTTP for tools | `httpx` (declared explicitly in the core dependencies) | core | S4 | **Implemented** |
| HTML to text | stdlib `html.parser` first; `trafilatura` only if quality demands it | core | S4 | **Implemented** (stdlib) |
| `robots.txt` | stdlib `urllib.robotparser` | core | S4 | **Implemented** |
| Persistence | SQLite (stdlib `sqlite3`, decided in S5; ADR-031) | core | S5 | **Implemented** |
| Optional cloud database | Supabase Postgres through a Postgres driver | `[db]` | S5 | Deferred (ADR-031) |
| Full-text search | SQLite FTS5 (LIKE fallback); Postgres full-text is deferred | - | S5 | **Implemented** |
| User interface | Streamlit (`>=1.65,<2`: the theme in `.streamlit/config.toml` and the graph's text alternative need it; CI tests 1.65 on Python 3.10 and the newest release on 3.11 and later) | `[ui]` | S6 | **Implemented** |
| Workflow visualisation | `st.graphviz_chart` (rendered in the browser, so no system Graphviz needed) | `[ui]` | S6 | **Implemented** |
| API | FastAPI + Uvicorn | `[api]` | S7 | **Implemented** |
| Container | Docker (development and self-hosting only) | - | S7 | **Implemented** |
| Tracing | OpenTelemetry SDK, console or OTLP exporter | `[otel]` | S9 | Not implemented (ADR-037) |
| Dependency audit | `pip-audit` (in CI) | dev | S9 | **Implemented** |
| Architecture rules | Own test using stdlib `ast` | dev | S1 | **Implemented** |

Python floor: **3.10** stays (ADR-016). Streamlit Community Cloud defaults to 3.12 and
supports every Python version that still receives security updates. CI runs 3.10 to
3.13.

## 3. Dependency justifications

| Dependency | Why it is needed | Licence | Could an existing dependency do it? | Maintenance |
| --- | --- | --- | --- | --- |
| `httpx` (made explicit) | Bounded, timeout-controlled fetching for research tools | BSD-3-Clause | It already ships with `openai`; declaring it only pins the contract | None new |
| `streamlit` | The public demo UI with the least front-end code, plus free hosting | Apache-2.0 | No | Large tree but well maintained; isolated in `[ui]` |
| `fastapi` + `uvicorn` | Typed REST API that reuses the Pydantic models | MIT / BSD-3-Clause | The stdlib `http.server` is not suitable for production | Popular, stable; isolated in `[api]` |
| `sqlalchemy` (if chosen in S5) | One code path for SQLite and Postgres | MIT | Stdlib `sqlite3` covers SQLite only and would mean duplicate SQL for Postgres | Mature; isolated in `[db]` |
| Postgres driver (`psycopg`) | Supabase connectivity | LGPL-3.0 | No | Optional, self-hosters only |
| `trafilatura` (only if needed) | Better main-content extraction than a simple HTML parser | Apache-2.0 | Partly: the stdlib `html.parser` handles simple pages | Added only if S4 evals show a quality gap |
| `opentelemetry-sdk` | Standard tracing for operators who want it | Apache-2.0 | Logs and events cover the basics | Optional |
| `pip-audit` (dev) | Known-vulnerability scan in CI | Apache-2.0 | No | Dev only |

## 4. Considered and rejected

| Option | Reason |
| --- | --- |
| LangChain / LangGraph / CrewAI / AutoGen | All free and open source, but each brings a large dependency tree and frequent API churn. The engine Campaign Forge needs (a bounded DAG with typed artifacts) is small, and owning it is part of the portfolio value. Revisit only if a needed feature would cost more than a week to build. |
| Native vendor SDKs (`google-genai`, `mistralai`, ...) | Every target vendor exposes an OpenAI-compatible endpoint. A native SDK is added only when a needed feature is missing there (ADR-003). |
| PyYAML for workflow files | JSON is in the stdlib and enough for machine-edited definitions (ADR-015) |
| Vector databases (Chroma, Qdrant, pgvector as a requirement) | Not needed for the first memory version. Full-text search comes first, and semantic search stays optional (project brief rule). |
| asyncio rewrite | The work is I/O-bound, the sync client is thread-safe, and Streamlit is synchronous. Threads keep the code simpler (ADR-009). |
| Hugging Face Spaces, Cloudflare Workers for hosting | No longer free for Docker or Streamlit (HF), or a 10 ms CPU limit (Cloudflare). See [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md). |
| Brave Search, Google Custom Search, Bing, DuckDuckGo scraping | Need a card, closed to new customers, retired, or unclear terms ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)) |

## 5. Packaging plan

```text
pip install campaign-forge              # core: library + CLI (7 runtime dependencies)
pip install "campaign-forge[ui]"        # + Streamlit app
pip install "campaign-forge[api]"       # + FastAPI service
pip install "campaign-forge[db]"        # + SQLAlchemy / Postgres driver (if chosen)
pip install "campaign-forge[research]"  # + optional extraction helpers
pip install "campaign-forge[all]"       # everything
pip install -e ".[dev]"                 # contributors
```

Shipped extras: `[ui]`, `[api]` and `[dev]`. `[db]`, `[research]` and `[all]` do not exist yet
(ADR-031, and the stdlib HTML parser has been enough).

Streamlit Community Cloud installs `app/requirements.txt`: the core dependencies plus
Streamlit. The package itself is not installed there, because the app imports it from
`src/`.
