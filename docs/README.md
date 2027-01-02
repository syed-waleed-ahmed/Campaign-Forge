# Documentation

Start with the [project README](../README.md) for an overview and a quickstart. The
[live preview](https://syed-waleed-ahmed.github.io/Campaign-Forge/) shows the campaign app without an
installation.

## Use Campaign Forge

| Page | Read it to |
| --- | --- |
| [Configuration](CONFIGURATION.md) | Look up a setting, its default and its effect |
| [HTTP API](API.md) | Work with campaigns, texts and runs over HTTP, and handle limits and errors |
| [Buffer and Brevo](CONNECTORS.md) | Hand approved posts and emails over, as drafts or for their day |
| [Webhook](WEBHOOK.md) | Hand approved texts to a CMS, n8n or a script |
| [Results](RESULTS.md) | Import reports, and get numbers from Google Analytics, Buffer and Brevo |
| [Claim rules](CLAIM_RULES.md) | Learn which phrases get a note because they need proof, and why |
| [Accessibility](ACCESSIBILITY.md) | See what is supported, what is known not to work well, and how to report a barrier |

The [OpenAPI schema](openapi.json) of the HTTP API is in this folder too.

## Understand Campaign Forge

| Page | Read it to |
| --- | --- |
| [Architecture](ARCHITECTURE.md) | See the layers, the workflow engine, the life of a run and the data model |
| [Agent catalog](AGENT_CATALOG.md) | Look up an agent, its contract, and the steps of each workflow |
| [Decision records](decisions/README.md) | Learn why it is built this way |
| [Technology](TECH_STACK.md) | See why each dependency is there, and what was rejected |

## Judge Campaign Forge

| Page | Read it to |
| --- | --- |
| [Examples](EXAMPLES.md) | Read what it writes, and look at the screens |
| [Benchmarks](BENCHMARKS.md) | See what was measured, when, with which model and with what limits |
| [Evaluations](../evals/README.md) | Run the measurements yourself |
| [Security model](SECURITY.md) | See the threats, the controls and what they leave open |

These files are records. They show what was produced or read, and stay as they are:

| Record | What it holds |
| --- | --- |
| [`examples/`](examples/) | A [campaign report from a live run](examples/full-campaign-live.md) and a [simulated one](examples/full-campaign-simulated.md) |
| [`benchmarks/`](benchmarks/) | The report of each live measurement, as JSON, text or Markdown |
| [Italian claim rules](ITALIAN_CLAIM_RULES.md) | The sheet with every Italian rule that a reader of the language checked. A script writes it from the rules |

## Operate Campaign Forge

| Page | Read it to |
| --- | --- |
| [Deployment](DEPLOYMENT.md) | Run it on your computer, with Docker or for a team, and back it up |
| [Free tiers](FREE_TIER_POLICY.md) | Know what each service gives for free, its terms, and how the cost stays at zero |

## Contribute to Campaign Forge

- [Contributing](../CONTRIBUTING.md): setup, checks, standards and pull requests
- [Code of conduct](../CODE_OF_CONDUCT.md): how people treat each other here
- [Security policy](../SECURITY.md): how to report a vulnerability
- [Changelog](../CHANGELOG.md): what changed in each version
