# Contributing to Campaign Forge

Thanks for your interest in improving Campaign Forge. This guide covers the
development setup, the standards the project holds itself to, and the workflow
for submitting changes.

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md). Security
problems are reported privately, as described in [SECURITY.md](SECURITY.md), not
in an issue.

## Ground rules

- **Free to run.** Nothing may require a paid service, a card or a paid model by
  default, and nothing may switch to one silently ([`docs/FREE_TIER_POLICY.md`](docs/FREE_TIER_POLICY.md)).
- **Honest numbers.** Benchmarks, metrics and claims in the docs come from real,
  dated runs ([`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)). Simulated output is always
  labeled as simulated.
- **No secrets anywhere.** Not in code, tests, fixtures, issues or screenshots.

## Getting started

1. Fork and clone the repository.
2. Create and activate a virtual environment (Python 3.11+):

   ```bash
   python -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   ```

3. Install the package with development dependencies (`ui`, `api` and `google`
   are for the Streamlit app, the campaign app, the HTTP API, Google Analytics
   and their tests):

   ```bash
   pip install -e ".[dev,ui,api,google]"
   ```

4. (Optional but recommended) install the pre-commit hooks:

   ```bash
   pip install pre-commit             # not part of the dev extra
   pre-commit install
   ```

## Development workflow

Create a branch off `main`, make your change, and keep it focused. Before
opening a pull request, make sure every quality gate passes locally:

```bash
ruff check .            # lint
ruff format .           # format
mypy src                # strict type-check
pytest --cov=campaign_forge --cov-fail-under=90   # tests, with the Streamlit pages
python evals/run_eval.py --offline   # end-to-end eval smoke (no API key)
campaign-forge bench full-campaign --offline --dataset injection \
  --baseline src/campaign_forge/evaluation/baselines/full-campaign.injection.json
```

Continuous integration runs these on Python 3.11, 3.12, and 3.13, with the
`full-campaign` evaluation and two more benchmarks. It also runs a Docker smoke
test of the API, `pip-audit` and `npm audit`, and the checks of the campaign app
below. A pull request will not be merged unless all of them pass. They also run once a week, so a new advisory or a dependency release that breaks the build
shows up without a push. Every action is pinned to a full commit SHA; the repository's
settings refuse one that is not.

**Baselines.** CI compares three offline benchmarks with the baselines in
`src/campaign_forge/evaluation/baselines/`. If your change deliberately changes a
workflow's calls or tokens, rerun the benchmark with `--save-baseline` and say why
in the pull request.

**Prompts.** `tests/data/prompts/` has one file for each prompt, with its `prompt_version` and
digests of the text that a model gets. If you change a prompt, or a text that several prompts
share, a test fails and names every prompt that changed. Raise the `prompt_version` of each one,
then run:

```bash
python -m tests.prompt_digests                  # write the digests of what changed
python -m tests.prompt_digests --show ad_copy   # read the prompts of one agent
python -m tests.prompt_digests --unreleased     # accept a version that was raised since the last release
```

The first command refuses a changed prompt that still has its old version. After a merge, run it
with `--unreleased`: it writes a file with a merge conflict again, so do not solve the conflict by
hand. A new field of the brief or the brand needs a value in `tests/data/prompt_samples.json`.
An optional field of the brief is only in the scenario `options`. If that is the only digest that
is new or changed, every other brief still gives the same prompt: keep the version, and run the
command with `--unreleased`.

**The campaign app** is in `web/` (Node.js 22.22 or newer). It has checks of its own, and CI
runs them too:

```bash
cd web
npm ci
npm run lint            # ESLint, types, and whether the API types are up to date
npm test                # components, without a server
npm run build           # into src/campaign_forge/web_dist, which FastAPI serves
npm run e2e             # the whole path in a browser, on the real server with the offline demo
```

`npm run e2e` starts its own servers with temporary data. It uses the `python` on your path, or
`CF_PYTHON`, and `CF_BROWSER=chrome` or `msedge` uses a browser that you have. While you work on
it, `npm run dev` reloads on every change and sends API calls to a server on port 8000. After a
change of the API, run `python scripts/export_openapi.py` and `npm run api`. A new endpoint needs a
line in `src/campaign_forge/api/permissions.py`, which says who may use it: without one it is
refused, and `tests/test_permissions.py` fails. A new control in the app that changes something asks
`useMay` first (`web/src/lib/may.ts`).

Its look is plain CSS ([ADR-069](docs/DECISIONS.md)). The colours, sizes and shared parts, such as
`.panel` for a sheet and `.open` for the link of a row, are in `web/src/styles.css`; a page adds
only what is its own. Icons come from `lucide-react`, and an icon without a word beside it needs a
hidden one. Look at a change at 360 and 1280 px, in light and in dark: the browser tests measure
contrast and width, but not whether it reads well.

**The preview** is the campaign app without a server, for a static host. In `web/preview/`, a
recorded campaign answers in the place of the API ([ADR-068](docs/DECISIONS.md)):

```bash
python scripts/record_preview.py   # record the sample campaign again
cd web
npm run preview:build              # into web/preview/dist
npm run preview:open               # look at it
npm run preview:e2e                # a browser on the files, below a path like that of GitHub Pages
```

`tests/test_preview.py` fails if the recording does not fit `docs/openapi.json`, or lacks an answer
that a page can ask for. Record it again then, and read what changed in it. If a rule for the texts
refuses a sample text, the script stops and says why: correct it in `web/preview/texts.json`. It
finds the new addresses itself, unless one needs a query whose values are not fixed: that takes a
line in `queries`. A new page needs nothing here: visitors can read it, but its buttons are hidden and its
fields do not work. One line for it in `web/preview/pages.tsx` lets it work or leaves it out. A new
control on a page that works there, such as the page of a text, is visible: hide it in
`web/preview/preview.css` if it needs the server.

**The Streamlit app.** `streamlit run app/streamlit_app.py` starts it in demo mode with no
key. Pages are tested headlessly with Streamlit's `AppTest` (`tests/test_app.py`).
CI installs the newest Streamlit, so type-check UI changes with that one. The look lives in `.streamlit/config.toml` (colours,
type, and the Archivo font the app serves from `app/static/fonts/`), in `app/style.css`
(the one rule the theme cannot express) and, for the workflow graph, in
`src/campaign_forge/ui/views.py`. Keep text at 4.5:1 and control borders at 3:1 in both
themes ([`docs/ACCESSIBILITY.md`](docs/ACCESSIBILITY.md)).

The `pytest` suite uses fake providers; the eval harness in `evals/` runs whole
workflows on unusual and adversarial briefs (see [`evals/README.md`](evals/README.md)).
Run it offline on every change, and live (`python evals/run_eval.py`) when you touch
prompts, parsing or a workflow.

## Coding standards

- **Type everything.** The package is checked with `mypy --strict`; add full
  annotations, including return types.
- **Validate at the boundary.** Prefer Pydantic models over raw dictionaries for
  data that crosses a module boundary.
- **No import-time side effects.** Importing a module must not read the network,
  raise on missing configuration, or configure global logging.
- **ASCII source.** Keep source files ASCII-only; if a non-ASCII character is
  genuinely needed at runtime, construct it in code (for example, `chr(0x2022)`).
- **Line length** is 100 characters (enforced by Ruff).
- **Docstrings** on public modules, classes, and functions; explain the "why",
  not just the "what".
- **Tests** accompany behavioural changes. The suite must stay fully offline -
  no real API keys or network calls. Inject a fake LLM client instead. When you
  fix a bug triggered by an unusual input, add that input shape to
  `src/campaign_forge/evaluation/datasets/corpus.json` so the eval harness guards against a regression.

## Adding a new agent

1. Define a class with a `spec: ClassVar[AgentSpec]` and a
   `run(inputs, ctx) -> AgentOutput` method. `StructuredAgent` in
   `src/campaign_forge/agents/library/common.py` does most of this for an agent that
   returns one JSON payload.
2. Make every model call through `ctx.complete(...)` or
   `ctx.complete_structured(...)`. These are budgeted, routed and recorded. Frame
   text from users, tools or models with `frame_untrusted(...)`.
3. Put its output contract in `src/campaign_forge/agents/schemas/` and add the class to
   `LIBRARY_AGENTS`, or ship it from another package through the
   `campaign_forge.agents` entry-point group.
4. Run `python -m tests.prompt_digests`, which records its prompts.
5. Use it in a `WorkflowDefinition` (a built-in template, or a JSON file
   checked with `campaign-forge workflows validate`).
6. Meet the definition of done in [`docs/AGENT_CATALOG.md`](docs/AGENT_CATALOG.md#principles),
   and test it with `FakeProvider` (see `tests/agent_helpers.py`).

`BaseAgent` and its subclasses belong to the classic pipeline: the `run` and `batch`
commands and `CampaignWorkflow`. New agents do not use them.

The import layers in `tests/security/test_architecture.py` apply to all code: a
module may import only from its own layer or a lower one.

## Commit messages and pull requests

- Write clear, imperative commit messages ("Add retry-after backoff", not
  "added").
- Keep pull requests small and single-purpose. Open an issue first to discuss
  larger or breaking changes.
- Update the documentation (`README.md`, `docs/ARCHITECTURE.md`) and
  `CHANGELOG.md` when your change affects behaviour or public API.

## Reporting bugs and proposing features

Use the issue templates: **Bug report** asks for the version, the provider or
mode, a minimal reproduction, and the expected and actual behaviour. **Feature
request** asks for the problem first. Never include real API keys or other secrets
in an issue.
