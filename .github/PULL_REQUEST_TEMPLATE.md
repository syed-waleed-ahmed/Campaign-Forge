## What and why

<!-- What does this change, and why is it needed? Link the issue it addresses. -->

## How it was tested

<!-- The commands you ran and what they showed. For a live run: provider, model, calls and tokens. -->

## Checklist

<!-- Tick what applies. CONTRIBUTING.md has the commands. -->

- [ ] `ruff check .`, `ruff format --check .` and `mypy src` pass
- [ ] `pytest` passes, and new behaviour has tests that need no key and no network
- [ ] `python evals/run_eval.py --offline` passes, and so do the benchmarks against their baselines (or a baseline is new on purpose, with the reason above)
- [ ] For a change in `web/`: `npm run lint`, `npm test`, `npm run build` and `npm run e2e` pass
- [ ] For a change of the API: `python scripts/export_openapi.py` and `npm run api` were run, and both files are committed
- [ ] Documentation and `CHANGELOG.md` are updated where behaviour changed, and a significant decision has a record in `docs/decisions/`
- [ ] No secrets, no required paid service, and no invented figure
