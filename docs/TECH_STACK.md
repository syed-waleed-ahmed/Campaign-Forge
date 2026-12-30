# Technology stack

What Campaign Forge is built with, why each dependency is there, and what was considered and rejected.

The policy is ADR-007: the core package stays light, and everything heavy sits behind an optional extra. A new dependency needs a reason, a licence that fits, a check that nothing already installed does the job, and a record in [DECISIONS.md](DECISIONS.md).

## The stack

| Concern | Choice | Installed with |
| --- | --- | --- |
| Language | Python 3.11 or newer (ADR-065); CI tests 3.11 to 3.13 | - |
| Models and validation | `pydantic`, `pydantic-settings` | core |
| Model providers | One client on the `openai` SDK, with profiles for Groq, Gemini, Mistral, Cloudflare Workers AI, and OpenAI (paid, so refused by default) (ADR-003) | core |
| Tests and demo mode | `FakeProvider` with a deterministic offline responder (own code) | core |
| Retries | `tenacity` | core |
| Orchestration | Own engine: a declarative DAG, a thread pool, budgets | core |
| Workflow definitions | JSON, and templates in Python (ADR-015) | core |
| Fetching for research | `httpx`, with the standard library's `html.parser` and `urllib.robotparser` | core |
| Persistence and search | SQLite with FTS5 through the standard library; JSON files for checkpoints (ADR-031) | core |
| Terminal output | `rich` | core |
| HTML export | `markdown-it-py`, with raw HTML disabled | core |
| Public demo, Run Inspector, Evaluation Lab | Streamlit, with workflow graphs drawn by `st.graphviz_chart` in the browser | `[ui]` |
| HTTP API | FastAPI and Uvicorn; Docker for self-hosting | `[api]` |
| Results from Google Analytics | `google-auth` signs in; the requests are the app's own (ADR-074) | `[google]` |
| Campaign app | React and TypeScript, with React Router and TanStack Query; plain CSS, icons of Lucide (ADR-044, ADR-069) | `npm ci` in `web/` |
| Its build and tests | Vite, ESLint, Vitest with Testing Library, Playwright with axe | `npm ci` in `web/` |
| Lint and format | `ruff` | `[dev]` |
| Types | `mypy --strict` with the pydantic plugin | `[dev]` |
| Tests | `pytest`, `pytest-cov`; the architecture rules are a test of their own, on the standard library's `ast` | `[dev]` |
| Preview without a server | The campaign app built as static files, with recorded answers (ADR-068) | `npm ci` in `web/` |
| CI | GitHub Actions, with `pip-audit` and `npm audit` for known vulnerabilities | - |

The version ranges are in [`pyproject.toml`](../pyproject.toml). Streamlit is `>=1.65,<2`, because the theme in `.streamlit/config.toml` and the text alternative of the graph need 1.65. CI tests the newest release.

```bash
pip install -e .                 # core: library and CLI
pip install -e ".[ui]"           # + the Streamlit app
pip install -e ".[api]"          # + the HTTP API and `campaign-forge serve`
pip install -e ".[google]"       # + results from Google Analytics
pip install -e ".[dev,ui,api,google]"   # everything, for contributors
```

Streamlit Community Cloud installs `app/requirements.txt`: the core dependencies plus Streamlit. The package itself is not installed there, because the app imports it from `src/`.

## Why these dependencies

| Dependency | Why it is needed | Licence | Could something already installed do it? |
| --- | --- | --- | --- |
| `openai` | A maintained client for every OpenAI-compatible endpoint, with typed errors and timeouts | Apache-2.0 | No |
| `pydantic`, `pydantic-settings` | Contracts for inputs, model output, artifacts and settings | MIT | No |
| `tenacity` | Bounded retries with backoff | Apache-2.0 | The SDK's own retries do not follow each provider's error messages |
| `rich` | Progress, tables and Markdown in the terminal | MIT | No |
| `httpx` | Bounded fetching for research tools | BSD-3-Clause | It comes with `openai` 2.x; declaring it makes the contract explicit |
| `markdown-it-py` | Safe HTML export | MIT | It comes with `rich`; declared for the same reason |
| `streamlit` | A public web app with little front-end code and free hosting | Apache-2.0 | No |
| `fastapi`, `uvicorn` | A typed API that reuses the Pydantic models | MIT, BSD-3-Clause | The standard library's `http.server` is not meant for production |
| `google-auth` | Signs the request for a token with the RSA key of a service account. It brings `cryptography`, `cffi`, `pycparser`, `pyasn1` and `pyasn1-modules` | Apache-2.0 | The standard library has no RSA |

The campaign app ships five packages to the browser, under the MIT and the ISC licence. Their exact versions are in [`web/package-lock.json`](../web/package-lock.json), and the build writes their licences to `licenses.md`.

| Package | Why it is needed | Could the platform do it? |
| --- | --- | --- |
| `react`, `react-dom` | An editor with unsaved text, versions and live state on one page | Not without writing a small framework |
| `react-router` | An address for every page and version, and a question before unsaved text is left | The browser cannot ask inside an app |
| `@tanstack/react-query` | One copy of the server's data for all pages, polling while a run executes, repeated requests | `fetch` has none of it |
| `lucide-react` | Icons that belong together. Only the ones in use are in the build | It would mean drawing about 40 of them |

## Considered and rejected

| Option | Reason |
| --- | --- |
| LangChain, LangGraph, CrewAI, AutoGen | Each brings a large dependency tree and frequent API changes. The engine needed here, a bounded DAG with typed artifacts, is small. |
| Native vendor SDKs (`google-genai`, `mistralai`, ...) | Every target vendor has an OpenAI-compatible endpoint. A native SDK is added only when a needed feature is missing there (ADR-003). |
| PyYAML for workflow files | JSON is in the standard library, and enough for definitions that a program edits (ADR-015) |
| Vector databases (Chroma, Qdrant, pgvector) | Full-text search is enough for brand profiles, notes and campaign history |
| A Postgres or Supabase store | Deferred until it can be tested against a real database (ADR-031) |
| A component library, Tailwind, a state library for the campaign app | The app has forms, tables, menus and dialogs, and the browser has all of these (ADR-069). |
| Next.js or another server for the campaign app | FastAPI already serves it, and nothing is rendered on a server |
| `asyncio` | The work waits on the network, the synchronous client is thread-safe, and Streamlit is synchronous. Threads keep the code simpler (ADR-009). |
| OpenTelemetry | Logs and events cover the current needs (ADR-037) |
| Hugging Face Spaces, Cloudflare Workers for hosting | Not free for Docker or Streamlit (Hugging Face), or a limit of 10 ms CPU per request (Cloudflare). See [FREE_TIER_POLICY.md](FREE_TIER_POLICY.md#hosting). |
| Brave Search, Google Custom Search, Bing, scraping DuckDuckGo | They need a card, are closed to new customers, are retired, or have unclear terms ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md#research-sources)) |
