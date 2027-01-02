# Technology

What Campaign Forge is built with, why each dependency is there, and what was considered and rejected.

- [Policy](#policy)
- [The stack](#the-stack)
- [Python dependencies](#python-dependencies)
- [Packages of the campaign app](#packages-of-the-campaign-app)
- [Considered and rejected](#considered-and-rejected)

## Policy

The core package stays small, and everything heavy is an optional extra
([ADR-007](decisions/0007-dependency-policy.md)). A new dependency needs

1. a reason;
2. a licence that fits the MIT License of the project;
3. a check that nothing already installed does the job;
4. a line on this page, and a [decision record](decisions/README.md) if the choice shapes the system.

```bash
pip install -e .                     # the library and the command line
pip install -e ".[api]"              # also the HTTP API and the campaign app
pip install -e ".[google]"           # also results from Google Analytics
pip install -e ".[dev,api,google]"   # everything, for contributors
```

The version ranges are in [`pyproject.toml`](../pyproject.toml), and the exact versions of the campaign
app in [`web/package-lock.json`](../web/package-lock.json).

## The stack

| Concern | Choice | Installed with |
| --- | --- | --- |
| Language | Python 3.11 or newer; CI tests 3.11 to 3.13 ([ADR-065](decisions/0065-python-3-11-image-and-backups.md)) | - |
| Models and validation | Pydantic and pydantic-settings | core |
| Model providers | One client on the `openai` SDK, with profiles for Groq, Gemini, Mistral, Cloudflare Workers AI and OpenAI. OpenAI is paid, so it is refused by default ([ADR-003](decisions/0003-one-openai-compatible-provider.md)) | core |
| Simulated answers and tests | `FakeProvider` with an offline responder, own code | core |
| Orchestration | Own engine: a declarative graph, a thread pool and budgets | core |
| Workflow definitions | JSON, and templates in Python ([ADR-015](decisions/0015-json-workflow-definitions.md)) | core |
| Research | `httpx`, and `html.parser` and `urllib.robotparser` of the standard library | core |
| Storage and search | SQLite with FTS5 through the standard library, JSON files for checkpoints ([ADR-031](decisions/0031-memory-on-sqlite.md)) | core |
| Terminal output | Rich | core |
| HTML export | markdown-it-py, with raw HTML switched off | core |
| HTTP API | FastAPI and Uvicorn, and a Docker image | `[api]` |
| Results from Google Analytics | `google-auth` signs in; the requests are own code ([ADR-074](decisions/0074-results-from-google-analytics.md)) | `[google]` |
| Campaign app | React, TypeScript, React Router and TanStack Query, with plain CSS ([ADR-044](decisions/0044-react-app-for-campaigns.md), [ADR-069](decisions/0069-app-navigation-in-plain-css.md)) | `npm ci` in `web/` |
| Build and tests of the app | Vite, ESLint, Vitest with Testing Library, Playwright with axe | `npm ci` in `web/` |
| Preview without a server | The campaign app as static files with recorded answers ([ADR-068](decisions/0068-preview-without-a-server.md)) | `npm ci` in `web/` |
| Lint, format and types | Ruff, and mypy in strict mode with the Pydantic plugin | `[dev]` |
| Python tests | pytest and pytest-cov. The architecture rules are a test on the `ast` module | `[dev]` |
| CI | GitHub Actions, with `pip-audit` and `npm audit` for known vulnerabilities | - |

## Python dependencies

| Dependency | Why it is needed | Licence | Could something already installed do it? |
| --- | --- | --- | --- |
| `openai` | A maintained client for every OpenAI-compatible endpoint, with typed errors and timeouts | Apache-2.0 | No |
| `pydantic`, `pydantic-settings` | Contracts for inputs, model output, artifacts and settings | MIT | No |
| `tenacity` | Bounded retries with backoff | Apache-2.0 | The retries of the SDK don't follow the error messages of each provider |
| `rich` | Progress, tables and Markdown in the terminal | MIT | No |
| `httpx` | Bounded fetching for the research tools | BSD-3-Clause | It comes with `openai` 2.x. Naming it makes the contract explicit |
| `markdown-it-py` | Safe HTML export | MIT | It comes with `rich`, and is named for the same reason |
| `fastapi`, `uvicorn` | A typed API that reuses the Pydantic models | MIT, BSD-3-Clause | `http.server` of the standard library is not made for production |
| `google-auth` | Signs the request for a token with the RSA key of a service account. It brings `cryptography`, `cffi`, `pycparser`, `pyasn1` and `pyasn1-modules` | Apache-2.0 | The standard library has no RSA |

`openai` stays below version 3, which uses another HTTP library
([ADR-025](decisions/0025-keep-openai-below-3.md)).

## Packages of the campaign app

Five packages reach the browser, under the MIT and the ISC licence. The build writes their licences to
`licenses.md`.

| Package | Why it is needed | Could the platform do it? |
| --- | --- | --- |
| `react`, `react-dom` | An editor with unsaved text, versions and live state on one page | Not without writing a small framework |
| `react-router` | An address for every page and version, and a question before unsaved text is left | The browser cannot ask inside an app |
| `@tanstack/react-query` | One copy of the server's data for all pages, polling while a run executes, repeated requests | `fetch` has none of it |
| `lucide-react` | Icons that belong together. Only the ones in use are in the build | It would mean drawing about 40 of them |

## Considered and rejected

| Option | Reason |
| --- | --- |
| LangChain, LangGraph, CrewAI, AutoGen | Each brings many dependencies and frequent API changes. The engine needed here, a bounded graph with typed artifacts, is small |
| SDKs of the vendors (`google-genai`, `mistralai`, ...) | Every provider in use has an OpenAI-compatible endpoint. A native SDK is added only when a needed feature is missing there ([ADR-003](decisions/0003-one-openai-compatible-provider.md)) |
| PyYAML for workflow files | JSON is in the standard library, and enough for definitions that a program edits ([ADR-015](decisions/0015-json-workflow-definitions.md)) |
| `trafilatura` for the text of web pages | `html.parser` is good enough for short excerpts. This library is the next step if evaluations show that it is needed |
| Vector databases (Chroma, Qdrant, pgvector) | Full-text search is enough for brand profiles, notes and the history of campaigns |
| A store on Postgres or Supabase | Deferred until it can be tested with a real database ([ADR-031](decisions/0031-memory-on-sqlite.md)) |
| A component library, Tailwind or a state library for the app | The app has forms, tables, menus and dialogs, and the browser has all of these ([ADR-069](decisions/0069-app-navigation-in-plain-css.md)) |
| Next.js or another server for the app | FastAPI serves it, and nothing is rendered on a server |
| `asyncio` | The work waits on the network, the synchronous client is thread-safe, and threads keep the code simpler ([ADR-009](decisions/0009-threads-not-asyncio.md)) |
| OpenTelemetry | Logs and events cover the needs ([ADR-063](decisions/0063-observability-without-a-service.md)) |
| Hugging Face Spaces or Cloudflare Workers for hosting | Docker is not free at the first, and the second allows 10 ms of CPU time for each request ([Free tiers](FREE_TIER_POLICY.md)) |
| Brave Search, Google Custom Search, Bing, scraping DuckDuckGo | They need a card, are closed to new customers, are retired, or have unclear terms ([Free tiers](FREE_TIER_POLICY.md)) |
