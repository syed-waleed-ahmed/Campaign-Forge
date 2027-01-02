# Configuration

Campaign Forge is configured through environment variables. Every setting is optional. For real texts, set
the key of one model provider; `CF_PROVIDER=fake` needs no key and answers with simulated texts.

Contents:
[how settings are read](#how-settings-are-read) ·
[provider keys](#provider-keys) ·
[provider and model](#provider-and-model) ·
[routing and policy](#routing-and-policy) ·
[retries and batches](#retries-and-batches) ·
[research](#research) ·
[storage](#storage) ·
[logs](#logs) ·
[HTTP API](#http-api) ·
[webhook](#webhook) ·
[Buffer and Brevo](#buffer-and-brevo) ·
[Google Analytics](#google-analytics) ·
[the Docker image](#the-docker-image) ·
[outside of the settings](#outside-of-the-settings)

## How settings are read

- The program reads the environment and a `.env` file in the working directory. The environment wins. Start
  from [`.env.example`](../.env.example), which has every setting with a comment.
- The values are read once, when the program starts. Start a server again after a change.
- "unset" means that the setting has no value: the feature is off, or a built-in choice applies.
- Maps are written as JSON, for example `CF_PROVIDER_MODELS={"mistral": "<model-id>"}`. Lists are separated by
  commas.
- Keep a line that you do not need commented out. An empty value is an error for a number, a switch, a choice
  or a map.
- An invalid value stops the program with a message that names the setting. A value for the webhook, Buffer,
  Brevo or Google Analytics that cannot be used only turns that feature off, and the app says why.
- The campaign app shows the settings in use under **Settings**. A key appears there only as "set" or "not set".

The settings are defined and validated in
[`src/campaign_forge/config.py`](../src/campaign_forge/config.py). A test compares this page with that file, so
every setting is listed here with its real default.

## Provider keys

One key is enough. Read [the free-tier policy](FREE_TIER_POLICY.md#llm-providers) first: some free tiers allow
the provider to use your prompts.

| Variable | Default | Effect |
| --- | --- | --- |
| `GROQ_API_KEY` | unset | Key for Groq, the default provider |
| `GEMINI_API_KEY` | unset | Key for Google Gemini. `GOOGLE_API_KEY` is accepted too |
| `MISTRAL_API_KEY` | unset | Key for Mistral |
| `CLOUDFLARE_API_TOKEN` | unset | Token for Cloudflare Workers AI |
| `CLOUDFLARE_ACCOUNT_ID` | unset | Account of that token. Cloudflare needs both |
| `OPENAI_API_KEY` | unset | Key for OpenAI, a paid provider that also needs `CF_FREE_ONLY=false` |
| `TAVILY_API_KEY` | unset | Key for the search tool Tavily ([research](#research)) |

Each of them is also accepted with the prefix `CF_`, for example `CF_GROQ_API_KEY`.

## Provider and model

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_PROVIDER` | unset | `groq`, `gemini`, `mistral`, `cloudflare`, `openai`, or `fake` for simulated texts. Unset: the provider that `CF_BASE_URL` belongs to, which is Groq |
| `CF_BASE_URL` | `https://api.groq.com/openai/v1` | Address of an OpenAI-compatible endpoint. Set it only for a proxy or an endpoint without a provider name; otherwise the address of `CF_PROVIDER` is used |
| `CF_MODEL` | `qwen/qwen3.8-27b` | If you set it, this model serves every agent of the provider. Unset: the provider's own default for each kind of agent |
| `CF_PROVIDER_MODELS` | unset | Model for each provider, as JSON. It serves every agent of that provider |
| `CF_TEMPERATURE` | `0.5` | For agents without a temperature of their own. From 0 to 2 |
| `CF_MAX_TOKENS` | `800` | Length of an answer for code that uses `LLMClient` itself. The agents have limits of their own; change one with `CF_AGENT_OVERRIDES`. At most 32,000 |
| `CF_STRICT_SCHEMA` | `true` | Groq and Gemini enforce the JSON Schema of an answer while the model writes it, where the model supports that ([ADR-060](decisions/0060-provider-enforced-answer-shape.md)). `false`: plain JSON |

What each provider needs:

| Provider | Default models | Free-tier eligible |
| --- | --- | --- |
| `groq` | `qwen/qwen3.8-27b`, and `openai/gpt-oss-120b` for the final report, for answers over 1,000 tokens, and to judge what the first one wrote | Yes |
| `gemini` | `gemini-3.5-flash-lite`, and `gemini-3.1-flash-lite` for the critic and the other agents that check texts | Yes |
| `mistral`, `cloudflare` | None: name one in `CF_PROVIDER_MODELS` or `CF_MODEL` | Yes |
| `openai` | None: name one in `CF_PROVIDER_MODELS` or `CF_MODEL` | No |
| `fake` | Simulated, no request leaves the program | Yes |

- **Without a model, no request is sent.** A run stops with a message, and a fallback provider is skipped.
- **A model that you name turns two choices off.** The defaults send a long answer to the stronger model of the
  provider ([ADR-035](decisions/0035-cap-aware-routing.md)) and let another model than the writer judge a text
  ([ADR-059](decisions/0059-critic-on-another-model.md)). With `CF_MODEL` or `CF_PROVIDER_MODELS`, one model
  does everything.
- **`CF_BASE_URL` never sends a key to another company.** The address of one provider together with the name of
  another is refused. An address that belongs to no known provider, without `CF_PROVIDER`, counts as not free
  and gets `GROQ_API_KEY`, or `OPENAI_API_KEY` if that is unset. The address of Cloudflare is made from the
  account id, so `CF_BASE_URL` has no effect there.

## Routing and policy

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_FREE_ONLY` | `true` | Refuse a provider that is not free-tier eligible before the first request. [What this guarantees, and what it cannot](FREE_TIER_POLICY.md#what-free_only-guarantees-and-what-it-cannot) |
| `CF_FALLBACK_PROVIDERS` | unset | Providers to try in this order when the first one is at a limit, or still gives no answer after its retries. One without a key or a model is skipped with a warning. The output records which provider answered |
| `CF_AGENT_OVERRIDES` | unset | Provider, model, temperature or `max_tokens` for single agents, as JSON, by the ids of the [agent catalog](AGENT_CATALOG.md) |
| `CF_PROVIDER_CONCURRENCY` | unset | Requests in flight at once for each provider, as JSON. Unset: 1 for Groq, whose free tier caps the output tokens of a minute, and no limit for the others. Raise it only on a paid tier |
| `CF_PROVIDER_REQUESTS_PER_MINUTE` | unset | Requests a minute to one model of a provider, as JSON, from 0 to 100,000. One more waits for its turn. Unset: what the free tier takes, which is known for Gemini. `0`: no limit |

Examples:

```bash
# Gemini first, Groq as a backup
CF_PROVIDER=gemini
CF_FALLBACK_PROVIDERS=groq

# A longer final report
CF_AGENT_OVERRIDES={"campaign_reporter": {"max_tokens": 3000}}

# A paid Gemini tier
CF_PROVIDER_REQUESTS_PER_MINUTE={"gemini": 150}
```

An answer that is cut off is asked for once more; then the step fails.

## Retries and batches

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_REQUEST_TIMEOUT` | `60.0` | Seconds for one request to a model |
| `CF_MAX_RETRIES` | `4` | How often a request is sent again after an error that can pass. It honours `Retry-After`. From 0 to 10 |
| `CF_MAX_WORKERS` | `4` | Campaigns at the same time in `campaign-forge batch`. From 1 to 64; `--workers` overrides it |

## Research

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_RESEARCH_TOOLS` | `wikipedia` | Search tools for the research agents: `wikipedia`, `tavily` (needs `TAVILY_API_KEY`), or both with a comma. Empty: no search |

Sources that you supply yourself work with every value. The free-tier policy has the
[free allowances and terms](FREE_TIER_POLICY.md#research-sources) of the tools.

## Storage

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_MEMORY_DB` | `outputs/campaign_forge.db` | SQLite file for campaigns, brands, results, members, history and notes |
| `CF_RUN_STORE` | `json` | Where runs are checkpointed: `json` for one file per run in `CF_RUNS_DIR`, or `sqlite` for the file `CF_MEMORY_DB` |
| `CF_RUNS_DIR` | `outputs/runs` | Folder for runs with `CF_RUN_STORE=json` |
| `CF_OUTPUT_DIR` | `outputs` | Folder for the briefs that `campaign-forge run` and `batch` save |
| `CF_MEMORY_HISTORY` | `true` | Remember completed runs as searchable campaign history |

Relative paths start from the working directory. [Back up and restore](DEPLOYMENT.md#back-up-and-restore) covers
all of them.

## Logs

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `CF_LOG_FORMAT` | `text` | `json` writes one object per line for a log collector, also for each API request and model call ([fields](DEPLOYMENT.md#logs)) |

Secrets are redacted in both formats.

## HTTP API

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_API_KEYS` | unset | API keys, separated by commas. Each key is a tenant of its own. At least 8 characters each; a key under 16 causes a warning. Unset: no program can use the API, and a request with a key gets 401 |
| `CF_API_RATE_LIMIT` | `120` | Requests in a minute for each key. The campaign app may send five times as many for each person. From 1 to 10,000 |
| `CF_API_RUN_LIMIT` | `10` | Requests in a minute that start work for a model, for each key or team: generate, resume, approve a step, change a text, ask the assistant. From 1 to 1,000 |
| `CF_API_MAX_ACTIVE_RUNS` | `4` | Background runs that one server process executes at once. From 1 to 64 |
| `CF_API_MAX_BODY_BYTES` | `2000000` | Largest request body in bytes. From 1,000 to 100,000,000 |
| `CF_API_HSTS_SECONDS` | `0` | Seconds of `Strict-Transport-Security` on answers over HTTPS. `0`: no header, because it belongs to the proxy. For a proxy that cannot send it ([deployment](DEPLOYMENT.md#behind-a-proxy)). At most 63,072,000, which is two years |

Create a key with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

[API.md](API.md) lists the limits that are fixed. Who may do what is in the
[security model](SECURITY.md#http-api).

## Webhook

[WEBHOOK.md](WEBHOOK.md) explains the message and has a command that makes a secret.

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_WEBHOOK_URL` | unset | Where approved texts go. It starts with `https://`; only a receiver on the same computer may use `http://localhost`. Unset: nothing is sent |
| `CF_WEBHOOK_SECRET` | unset | Signs every message: `whsec_` and 24 to 64 random bytes in base64. Needed with the address |
| `CF_WEBHOOK_PRIVATE_HOSTS` | unset | Hosts that may be on this computer or in a private network, or use another port than 80 and 443, separated by commas |
| `CF_WEBHOOK_ON_APPROVAL` | `false` | Send every text at the moment it is approved, and not only when a person asks |

## Buffer and Brevo

[CONNECTORS.md](CONNECTORS.md) explains which permissions the keys need.

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_BUFFER_API_KEY` | unset | Approved posts can go to this Buffer account, as drafts or for their day. Unset or empty: not connected |
| `CF_BREVO_API_KEY` | unset | Approved emails can go to this Brevo account, always as drafts. Unset or empty: not connected |

## Google Analytics

Both settings are needed, and the extra `google`: `pip install -e ".[google]"`.
[RESULTS.md](RESULTS.md#google-analytics) has the steps.

| Variable | Default | Effect |
| --- | --- | --- |
| `CF_GA4_PROPERTY_ID` | unset | Number of the Google Analytics 4 property. Unset: the page Results does not offer Google Analytics |
| `CF_GA4_KEY_FILE` | unset | Path of the service account's JSON key, outside of this folder. The key itself is in no setting, database or log |

The webhook, Buffer, Brevo and Google Analytics belong to the whole server: every tenant uses the same ones.

## The Docker image

The [Dockerfile](../Dockerfile) sets other defaults, so that everything that is stored is on the volume `/data`:

```bash
CF_RUN_STORE=sqlite
CF_MEMORY_DB=/data/campaign_forge.db
CF_RUNS_DIR=/data/runs
CF_OUTPUT_DIR=/data/briefs
```

Compose passes `.env` to the container when the file exists, and does not start without `CF_API_KEYS`.

## Outside of the settings

These variables are read by other programs, and never from `.env` by Campaign Forge itself.

| Variable | Default | Effect |
| --- | --- | --- |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Read by the web server uvicorn: the proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` are believed, as addresses or networks ([behind a proxy](DEPLOYMENT.md#behind-a-proxy)) |
| `PREVIEW_BASE` | `/Campaign-Forge/` | Read by `npm run preview:build`: the path below which the preview is served, with a slash at both ends |
