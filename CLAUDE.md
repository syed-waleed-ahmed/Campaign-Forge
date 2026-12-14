# CLAUDE.md

Guidance for AI coding agents working in this repository. Read the doc for the area you touch: [README](README.md),
[CONTRIBUTING](CONTRIBUTING.md), [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md),
[API](docs/API.md), [deployment](docs/DEPLOYMENT.md), [free-tier policy](docs/FREE_TIER_POLICY.md).

## What this is

Campaign Forge turns a product brief into a reviewed, evidence-backed marketing campaign with a graph of LLM agents,
and must stay usable on free tiers only. One Python 3.10+ package, `campaign_forge` (`src/` layout), ships four ways
on the same engine: the `campaign-forge` CLI, a Streamlit app in `app/` (public demo at
https://campaign-forge.streamlit.app/), a FastAPI service in a Docker image, and a library.

## Environment

Python 3.12 virtualenv in `.venv/`, made with uv:

    uv venv --seed --python 3.12 .venv
    uv pip install --python .venv/Scripts/python.exe -e ".[dev,ui,api]"

Run tools through the venv, not a global Python.

## Commands

From the repository root:

```bash
.venv/Scripts/python -m pytest                       # whole suite, fully offline
.venv/Scripts/python -m pytest tests/test_parsing.py -k "<expr>"   # a single file or test
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format .                # CI runs `ruff format --check .`
.venv/Scripts/python -m mypy src                     # strict
.venv/Scripts/python -m campaign_forge --help        # CLI (same as the campaign-forge script)
.venv/Scripts/python -m streamlit run app/streamlit_app.py   # web app, demo mode needs no key
.venv/Scripts/python -m campaign_forge.api           # API on 127.0.0.1:8000, needs CF_API_KEYS
.venv/Scripts/python evals/run_eval.py --offline --min-pass-rate 1.0
.venv/Scripts/python -m campaign_forge bench full-campaign --offline \
  --baseline src/campaign_forge/evaluation/baselines/full-campaign.corpus.json
.venv/Scripts/python scripts/export_openapi.py       # rewrite docs/openapi.json
```

CI (`.github/workflows/ci.yml`) enforces, on Python 3.10 to 3.13: `ruff check`, `ruff format --check`, `mypy src`,
pytest with `--cov-fail-under=90`, `evals/run_eval.py --offline` (also with `--workflow full-campaign`) and three
offline `bench` runs against their baselines. Two more jobs run `pip-audit` on the resolved runtime dependencies, and
build the Docker image and smoke-test the API in it (`scripts/api_smoke.py`). Live LLM calls never run in CI (ADR-017).

## Architecture in brief

- Imports point downward only, enforced by `tests/security/test_architecture.py` (its `LAYERS` map): exceptions,
  parsing, security, domain and models at the bottom; then config and loaders; providers, tools, llm and memory;
  core; agents; orchestration, services and exports; and cli, ui and api on top. The same test bans `eval`, `exec`,
  `subprocess` and `pickle` in the package.
- `orchestration/engine.py` runs a `WorkflowDefinition` (built-ins in `orchestration/templates.py`, or a JSON file) as
  a checkpointed DAG of agent steps, with a critic, bounded retries and revisions, and a pause on rate limits that
  resumes later (`orchestration/store.py`). Agents are classes with an `AgentSpec` (`core/agent.py`), live in
  `agents/library/`, and register in `core/registry.py`. Model calls go through `providers/` (one OpenAI-compatible
  implementation plus vendor profiles, a router, and `FakeProvider` for offline use).
- The v1 API (`workflow.py` `CampaignWorkflow`, `llm.py`, `agents/legacy.py`) still works and runs on the engine as
  the `classic-campaign` template (ADR-023).
- `services/platform.py` is the one object the API (`api/app.py`, `create_app` factory) and the UI (`ui/` view models,
  thin page files in `app/views/`) call. CLI subcommands are in `cli.py`, `cli_runs.py`, `cli_memory.py` and
  `cli_bench.py`.
- Settings are `config.py` `Settings`: `CF_` prefix, a `.env` file, and unprefixed provider keys. `.env.example` lists
  the variable names. Memory and runs are stdlib SQLite.
- Decisions are in `docs/DECISIONS.md`, an append-only ADR log: add a superseding ADR instead of editing one.

## Conventions

- Ruff (line length 100, rules E W F I B UP C4 SIM) and mypy `--strict` with full annotations. Both are pinned to
  exact versions in `pyproject.toml` that must match the `rev` in `.pre-commit-config.yaml`, so CI checks what was
  checked locally: bump the pin and the hook together.
- Source files are ASCII only; build a non-ASCII character at runtime (for example `chr(0x2022)`). No import-time side
  effects: importing a module must not touch the network, raise on missing config, or configure logging.
- Pydantic models, not raw dicts, across module boundaries. A 2.0 agent makes every model call through
  `ctx.complete(...)` or `ctx.complete_structured(...)` so it is budgeted and recorded; a v1 agent wraps untrusted
  text with `self._data(...)`.
- Tests stay offline: inject `FakeLLM` (`tests/conftest.py`) or `FakeProvider` (`tests/orchestration_helpers.py`). A bug
  from an unusual input adds that shape to `src/campaign_forge/evaluation/datasets/corpus.json`.
- Numbers in docs come from real, dated runs, and simulated output is labeled as simulated. Nothing may default to a
  paid service or switch to one silently.
- Update docs and `CHANGELOG.md` (Keep a Changelog, `Unreleased` section) in the same change as the behaviour. Commit
  messages are imperative ("Add retry-after backoff").
- Workflows pin every action to a full commit SHA with a `# vX.Y.Z` comment, which Dependabot updates, and check
  out with `persist-credentials: false`. Keep both when adding a step.

## Gotchas

- `filterwarnings = ["error"]` in pytest: any new warning fails the suite, except one Starlette httpx notice. A test
  also fails if a package sqlite connection is left open (autouse fixture in `tests/conftest.py`).
- `tests/test_api.py` and `tests/test_app.py` use `importorskip`: without the `api` and `ui` extras they skip
  silently, so install `[dev,ui,api]`.
- `docs/openapi.json` is compared with the live schema by a test. After an API change run
  `scripts/export_openapi.py`.
- The three offline benchmark baselines in `src/campaign_forge/evaluation/baselines/` gate CI. If a change deliberately
  alters a workflow's calls or tokens, rerun `bench` with `--save-baseline` and say why in the pull request.
- `openai>=1.30,<3` must not move: 3.x swaps httpx for httpx2 (ADR-021, ADR-025).
- `app/requirements.txt` is what Streamlit Community Cloud installs, and the app imports the package from `src/`
  without installing it. Keep it in step with the core dependencies and the `ui` extra in `pyproject.toml`.
- `Settings` reads `.env` from the working directory. `isolated_settings()` reads no environment on purpose, so a
  public live session cannot reach the deployment's other keys (ADR-037): do not swap it for `Settings()`.
- `CF_FREE_ONLY` defaults to true and refuses paid providers (OpenAI needs `CF_FREE_ONLY=false`). Keys are `SecretStr`.
  `.env` and `.streamlit/secrets.toml` are gitignored; never commit either.
- Mypy targets 3.10 and does not follow numpy, pandas or pyarrow (see the override in `pyproject.toml`). Python 3.10
  installs an older Streamlit than 3.11 and up, so a UI type error can show on one version only; CI covers all four.

## Knowledge graph

`graphify-out/` holds a locally generated graphify knowledge graph of this repository; it is gitignored.

- For architecture questions, read `graphify-out/GRAPH_REPORT.md` (most connected nodes and communities) before
  opening many files. Leave the folder out of searches and edits.
- After changing code, refresh it with `graphify update .` (AST only, no LLM calls).
