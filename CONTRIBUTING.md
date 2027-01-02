# Contributing

Thank you for helping to improve Campaign Forge. This guide covers the ground rules, the setup, the
checks and the way to a merged pull request.

Everyone who takes part follows the [code of conduct](CODE_OF_CONDUCT.md). Report security problems
[in private](SECURITY.md), never in an issue.

## Contents

- [Ground rules](#ground-rules)
- [Ways to contribute](#ways-to-contribute)
- [Setup](#setup)
- [Checks](#checks)
- [Coding standards](#coding-standards)
- [Adding an agent](#adding-an-agent)
- [Changing a prompt](#changing-a-prompt)
- [Changing the API](#changing-the-api)
- [Working on the campaign app](#working-on-the-campaign-app)
- [Working on the preview](#working-on-the-preview)
- [Documentation](#documentation)
- [Commits and pull requests](#commits-and-pull-requests)

## Ground rules

- **Free to run.** Nothing requires a paid service, a card or a paid model by default, and nothing
  switches to one silently. [Free tiers](docs/FREE_TIER_POLICY.md) has the rules.
- **Honest numbers.** A figure in the documentation comes from a real, dated run or from a labelled set.
  Simulated output is always labeled as simulated.
- **No secrets.** Not in code, tests, fixtures, issues or screenshots, not even an expired key.
- **People decide.** Nothing publishes, sends or spends without a person who asked for it.

## Ways to contribute

- **Report a bug** or **suggest a feature** with the issue forms. A bug report needs the version, the
  provider or mode, and the smallest steps that show the problem.
- **Improve the documentation.** Small corrections can go straight into a pull request.
- **Add a brief** to the evaluation corpus when a kind of input breaks a workflow.
- **Change the code.** For anything larger than a fix, open an issue first, so that we can agree on the
  approach.

## Setup

You need Python 3.11 or newer, and Node.js 22.22 or newer for the campaign app. Fork the repository if
you can't push to it, and clone your fork.

```bash
git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
cd Campaign-Forge
python -m venv .venv
source .venv/bin/activate            # Windows (PowerShell): .venv\Scripts\Activate.ps1
pip install -e ".[dev,api,google]"
pip install pre-commit               # optional: not part of an extra
pre-commit install
```

| Extra | Adds |
| --- | --- |
| `dev` | pytest, coverage, Ruff and mypy |
| `api` | FastAPI and Uvicorn, for the HTTP API and the campaign app |
| `google` | `google-auth`, for results from Google Analytics |

The tests need no key and no network: providers are faked and HTTP is mocked.

## Checks

CI runs the checks below on every pull request, on every push to `main` and once a week. All of them must
pass before a merge. Run those that your change can affect.

**Python**, on 3.11, 3.12 and 3.13:

| Check | Command |
| --- | --- |
| Lint | `ruff check .` |
| Format, also of Python code in Markdown | `ruff format --check .` (`ruff format .` corrects it) |
| Types, strict | `mypy src` |
| Tests, with at least 90% branch coverage | `pytest --cov=campaign_forge --cov-fail-under=90` |
| Evaluation of the classic pipeline, offline | `python evals/run_eval.py --offline --min-pass-rate 1.0` |
| Evaluation of `full-campaign`, offline | `python evals/run_eval.py --offline --workflow full-campaign --min-pass-rate 1.0` |
| Three benchmarks against their baselines, offline | [below](#baselines) |

**Campaign app and preview**, in `web/`:

| Check | Command |
| --- | --- |
| Lint, types, and API types that match `docs/openapi.json` | `npm run lint` |
| Component tests | `npm test` |
| Build into `src/campaign_forge/web_dist` | `npm run build` |
| Browser tests on the real server with simulated answers | `npm run e2e` |
| Build and browser tests of the preview | `npm run preview:build` and `npm run preview:e2e` |

CI also checks that a wheel contains the built app.

**Dependencies and image:**

| Check | Command |
| --- | --- |
| Known vulnerabilities in the runtime packages of every extra | `pip-audit` on the resolved versions of `.[api,google]` |
| Known vulnerabilities in what the app ships to a browser | `npm audit --omit=dev --package-lock-only`, in `web/` |
| Docker image: build, health, a simulated campaign, a backup | `docker build -t campaign-forge:ci .`, then `python scripts/api_smoke.py <url> <key>` on a container with `CF_PROVIDER=fake` |

The exact steps are in [`ci.yml`](.github/workflows/ci.yml). Every action there is pinned to a full
commit SHA, and the settings of the repository refuse one that is not.

### Baselines

The baselines hold the calls, tokens and pass rate of each case, so that a workflow does not change by
accident:

```bash
B=src/campaign_forge/evaluation/baselines
campaign-forge bench full-campaign --offline --baseline $B/full-campaign.corpus.json
campaign-forge bench full-campaign --offline --dataset injection --baseline $B/full-campaign.injection.json
campaign-forge bench seo-content-pack --offline --baseline $B/seo-content-pack.corpus.json
```

If your change alters calls or tokens on purpose, run the benchmark with `--save-baseline <file>` and say
why in the pull request.

### Live evaluations

When you change a prompt, the parsing of answers or a workflow, also run a live evaluation with your own
key: `python evals/run_eval.py`. [Evaluations](evals/README.md) describes the scripts, and what each
costs.

## Coding standards

- **Python files are ASCII only**, so that an invisible or look-alike character cannot hide in them.
  Build a character that is needed at runtime in code, for example `chr(0x2022)`. A test enforces this.
- **Imports point downward.** A module imports only from its own [layer](docs/ARCHITECTURE.md#layers) or
  a lower one. The API and the command line hold no business logic. `tests/security/test_architecture.py`
  enforces it.
- **No code execution.** The package uses no `eval`, `exec`, `subprocess` or `pickle`. The same test
  checks it.
- **Type everything.** The package passes `mypy --strict`.
- **Validate at the boundary.** Data that crosses a module boundary is a Pydantic model, not a raw
  dictionary.
- **No side effects on import.** Importing a module reads no network, requires no configuration and sets
  up no logging.
- **Untrusted text is data.** Text from users, files, pages, memory or a model enters a prompt only
  through `frame_untrusted(...)`.
- **Lines have at most 100 characters.** Ruff enforces it.
- **Docstrings** on public modules, classes and functions say why, not only what.
- **Tests come with a change of behaviour**, and they stay offline. After a fix for an unusual input, add
  its shape to `src/campaign_forge/evaluation/datasets/corpus.json`.
- **A new dependency needs a reason.** [Technology](docs/TECH_STACK.md) has the policy.

## Adding an agent

1. Write a class with a `spec: ClassVar[AgentSpec]` and a method `run(inputs, ctx) -> AgentOutput`.
   `StructuredAgent` in `src/campaign_forge/agents/library/common.py` does most of this for an agent that
   returns one JSON payload.
2. Make every model call through `ctx.complete(...)` or `ctx.complete_structured(...)`, so that it is
   counted, routed and recorded.
3. Put the output contract into `src/campaign_forge/agents/schemas/`, and add the class to
   `LIBRARY_AGENTS`. An agent in another package registers through the entry point group
   `campaign_forge.agents` instead.
4. Use it in a workflow: a built-in template, or a JSON file that `campaign-forge workflows validate`
   accepts.
5. Record its prompts with `python -m tests.prompt_digests`.
6. Test it with `FakeProvider`, as the helpers in `tests/agent_helpers.py` do, and meet the definition of
   done in the [agent catalog](docs/AGENT_CATALOG.md#principles).

`BaseAgent` and its subclasses belong to the classic pipeline, which is `campaign-forge run`, `batch` and
`CampaignWorkflow`. New agents don't use them.

## Changing a prompt

`tests/data/prompts/` has one file for each agent, with its `prompt_version` and digests of what the
model gets. A change of a prompt, or of a text that several prompts share, fails a test that names every
prompt concerned.

1. Raise the `prompt_version` of each prompt that the test names.
2. Write the digests:

```bash
python -m tests.prompt_digests                  # refuses a changed prompt with its old version
python -m tests.prompt_digests --show ad_copy   # prints the prompts of one agent
python -m tests.prompt_digests --unreleased     # accepts a version that was raised since the last release
```

- After a merge conflict in these files, don't solve it by hand. Run the command with `--unreleased`.
- A new field of the brief or the brand needs a value in `tests/data/prompt_samples.json`.
- If only the digest of the scenario `options` changes, other briefs still give the same prompt. Keep the
  version and use `--unreleased`.

## Changing the API

1. Give a new endpoint a line in `src/campaign_forge/api/permissions.py`, which says who may use it.
   Without one it is refused, and `tests/test_permissions.py` fails.
2. Run `python scripts/export_openapi.py`, and then `npm run api` in `web/`. Commit both files.
3. Record the preview again if `tests/test_preview.py` asks for it ([below](#working-on-the-preview)).
4. Update [HTTP API](docs/API.md).

## Working on the campaign app

The app is in `web/`: React, TypeScript and plain CSS
([ADR-069](docs/decisions/0069-app-navigation-in-plain-css.md)).

```bash
CF_PROVIDER=fake CF_API_KEYS=dev-key-0123456789 python -m campaign_forge.api   # on port 8000

# In a second terminal. Sign in with the key.
cd web
npm ci
npm run dev            # reloads on every change
```

- **Browser tests** run on the built app, so run `npm run build` first. They start their own servers with
  temporary data, and use the `python` on your path or `CF_PYTHON`. `CF_BROWSER=chrome` or `msedge` uses
  an installed browser.
- **Permissions.** A control that changes something asks `useMay` first (`web/src/lib/may.ts`).
- **Styles.** Colours, sizes and shared parts are in `web/src/styles.css`. A page adds only what is its
  own.
- **Icons** come from `lucide-react`. An icon without a visible word needs a hidden one.
- **Look at the change** at 360 and 1280 px, in light and in dark. Text needs a contrast of 4.5:1 and the
  border of a control 3:1 ([Accessibility](docs/ACCESSIBILITY.md)).

## Working on the preview

The preview is the campaign app as static files. A recorded campaign in `web/preview/` answers in the
place of the API ([ADR-068](docs/decisions/0068-preview-without-a-server.md)).

```bash
python scripts/record_preview.py     # record the sample campaign again
cd web
npm run preview:build                # into web/preview/dist
npm run preview:open                 # look at it
npm run preview:e2e                  # test it in a browser
```

- `tests/test_preview.py` fails when the recording doesn't fit `docs/openapi.json` or lacks an answer.
  Record it again and read what changed.
- If a rule refuses a sample text, the script stops and says why. Correct the text in
  `web/preview/texts.json`.
- An endpoint that needs a query without fixed values takes a line in `queries` of the script.
- A new page is for reading only, until it has a line in `web/preview/pages.tsx`. A new control on a page
  that works there, and that needs the server, is hidden in `web/preview/preview.css`.

The workflow [`preview.yml`](.github/workflows/preview.yml) publishes the preview when a maintainer
starts it.

## Documentation

- **Update the page that describes what you change.** The [index](docs/README.md) lists all pages. Each
  fact stands in one page, and others link to it.
- **Describe today's state.** History belongs in the [changelog](CHANGELOG.md) and the decision records.
- **Describe every setting** in [Configuration](docs/CONFIGURATION.md) and in `.env.example`. A test
  compares the page with the code, and checks that every relative link leads to a file and a heading.
- **Write a decision record** for a significant decision: one that shapes the system, limits later
  choices or changes an earlier decision. It is a file of its own in
  [`docs/decisions/`](docs/decisions/README.md), with the next number.
- **Add a live measurement** to [Benchmarks](docs/BENCHMARKS.md) together with its report in
  `docs/benchmarks/`.
- **Leave generated files and records as they are.** Scripts write `docs/openapi.json` and
  `docs/ITALIAN_CLAIM_RULES.md` (`python scripts/export_italian_rules.py`). `docs/benchmarks/` and
  `docs/examples/` hold the output of real runs.

## Commits and pull requests

1. Create a branch from `main`.
2. Make one change for each pull request. Smaller ones are reviewed sooner.
3. Write commit messages in the imperative: "Add retry-after backoff", not "added".
4. Add an entry under "Unreleased" in the [changelog](CHANGELOG.md) if users will notice the change. A
   breaking change says what a user must do.
5. Open the pull request and fill in the template. All checks have to pass before it is merged.

By contributing, you agree that your work is published under the [MIT License](LICENSE).
