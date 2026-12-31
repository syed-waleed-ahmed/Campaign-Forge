# Free-tier policy

Campaign Forge must be fully usable without paid subscriptions, paid APIs or a credit card. This document has [the rules](#rules), which are stable, and the facts behind them, which change. Each fact carries its date and source.

- **Last verified:** Gemini on 2026-12-29, Groq's limits on 2026-12-22, the other facts on 2026-11-10 unless they carry a date of their own.
- **Method:** official documentation, pricing and terms pages. Facts that could only be found in third-party sources, or that the official pages contradict, are marked **UNVERIFIED** and are never used as hard-coded limits.

## Rules

1. **No paid dependency is ever mandatory.** This covers LLMs, search, vector databases, image generation, monitoring, hosting and agent frameworks.
2. **No credit card is needed for the core deployment.** Services that need a card to activate (for example Brave Search API) are excluded from defaults, and documented as optional at most.
3. **No automatic paid usage.** The code never enables billing, never targets paid-only models in `FREE_ONLY` mode, and never upgrades a plan.
4. **No silent model or provider switching.** A fallback provider is used only if the operator lists it explicitly, and every artifact records the provider and model that actually ran (ADR-010).
5. **Bounded retries only.** The system honours `Retry-After`, uses bounded exponential backoff, and never retries indefinitely.
6. **When a quota is exhausted, the run pauses and keeps its state.** It does not fail away its completed work. The user gets a clear quota message and can resume later.
7. **Free quotas are not assumed to be stable.** Limits live in provider profiles (configuration), not in code. The engine's own budgets protect the user whatever the provider allows.
8. **Private data stays out of the public demo.** Some free tiers allow the provider to use prompts to improve its products ([below](#llm-providers)). The demo says so visibly and discourages confidential input.
9. **Live LLM calls are never part of mandatory CI.**

## What `FREE_ONLY` guarantees, and what it cannot

`FREE_ONLY=true` is the default. In this mode Campaign Forge:

- only calls provider profiles marked `free_tier: true` in configuration;
- refuses any other provider before the first request, and explains why.

It does not know which models of a free provider cost money. Without billing on the account, the provider refuses those itself.

`FREE_ONLY` covers every entry point, including `campaign-forge run` and `batch` (ADR-023). Only code that constructs an `LLMClient` directly bypasses the router.

What it **cannot** do is see your provider account's billing status. If billing is enabled on the account behind your API key, the provider may bill usage above the free allowance. To stay strictly free, use keys from accounts **with no billing method attached**, or with a provider-side spend limit of zero where one exists. The secrets checklist in [DEPLOYMENT.md](DEPLOYMENT.md) repeats this advice.

## LLM providers

| Provider | Free tier, no card | Free models | Free limits | Data use on the free tier | OpenAI-compatible endpoint |
| --- | --- | --- | --- | --- | --- |
| **Groq** | Yes (free plan) | **Verified live 2026-11-10:** `qwen/qwen3.8-27b` (default), `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `allam-2-7b`. | **Read in the console and Groq's rate-limit docs, 2026-12-22**, per model: 10 requests per minute, 100 requests per day, 8,000 tokens per minute and 200,000 tokens per day. `qwen/qwen3.8-27b` also has a cap on output tokens ([below](#what-follows-for-the-design)). | **UNVERIFIED** | Yes, `https://api.groq.com/openai/v1`; JSON mode and `usage` verified live. Strict JSON Schema is documented for the three Qwen and gpt-oss models; used live on 2026-12-29 with `openai/gpt-oss-120b` ([ADR-060](DECISIONS.md)) |
| **Google Gemini** (AI Studio) | Yes; the free tier needs no linked billing account | **Verified live 2026-12-29:** `gemini-3.5-flash-lite` (default) and `gemini-3.1-flash-lite` (critic), with JSON mode. The pricing page also lists `gemini-3.8-flash` and `gemini-3.6-flash` as free of charge, but both were overloaded that day (HTTP 503 or no answer in 45 seconds). | **Read in the AI Studio console of a new free project, 2026-12-29**, per model: Flash-Lite 3.5 and 3.1 have 15 requests per minute, 250,000 input tokens per minute and 500 requests per day; Flash 3.8 and 3.6 have 5 requests per minute and 20 per day. Per project, not per key; the daily count resets at midnight Pacific time. | Free-tier data **is used to improve Google products and may be read by human reviewers.** For users in the EEA, Switzerland and the UK the data terms of the paid services apply instead, but an app offered to users there may use **only paid services**. | Yes, `https://generativelanguage.googleapis.com/v1beta/openai/`; `json_object` and `usage` verified live. JSON Schema verified live on 2026-12-29 with the default model ([ADR-060](DECISIONS.md)); for the other Flash models it is documented only |
| **Mistral** | Yes, the "Experiment" free plan. The pricing page separately mentions monthly free API credits (the two pages conflict). | Many API models; some (e.g. Devstral 2) are paid | Per organisation: requests per second, tokens per minute and tokens per month; the free mode has the lowest limits | **Conflicting.** The help centre says data is used for training by default unless you opt out (Admin > Privacy). The API documentation says API data is not used for training. Treat it as "may be used" and opt out. | Yes (OpenAI-style chat completions) |
| **Cloudflare Workers AI** | Yes, on the Workers Free plan | Many models; some are paid-only, and on the free plan those return HTTP 403 (internal error 5035) | **10,000 Neurons per day**, reset at 00:00 UTC. When exhausted: HTTP 429, "Account limited" (internal error 3036). | **UNVERIFIED** | Yes, `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1` (`/chat/completions`, `/embeddings`) with a Cloudflare API token |

Sources:
- Groq: [rate limits](https://console.groq.com/docs/rate-limits), [billing FAQs](https://console.groq.com/docs/billing-faqs), [structured outputs](https://console.groq.com/docs/structured-outputs)
- Gemini: [pricing](https://ai.google.dev/gemini-api/docs/pricing), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [billing](https://aistudio.google.com/docs/billing), [terms](https://aistudio.google.com/docs/terms), [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai), [structured output](https://aistudio.google.com/docs/structured-output)
- Mistral: [pricing](https://mistral.ai/pricing/), [rate limits](https://help.mistral.ai/en/articles/698531-why-am-i-hitting-api-rate-limits-and-how-do-i-increase-them), [training opt-out](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training), [Vibe 2.0 note on the Experiment plan](https://mistral.ai/news/mistral-vibe-2-0/)
- Cloudflare: [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [errors](https://developers.cloudflare.com/workers-ai/platform/errors/), [OpenAI compatibility](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)

### What follows for the design

- **Groq is the default provider for the public live mode** (ADR-019). It is already integrated and tested, it is fast, it needs no card, and no regional restriction was found. Two of Google's own terms make Gemini unsuitable for an open public demo:
  - data of visitors outside the EEA, Switzerland and the UK could be used to improve Google products and read by human reviewers;
  - an app offered to users in the EEA, Switzerland or the UK may use only paid services.

  Gemini stays a first-class, configurable provider for local use and for your own server.
- **Model IDs are not hard-coded from this table.** Free model lists change often. Only the profiles of Groq and Gemini have default models, checked with live requests; for the other providers the user names a model in `CF_PROVIDER_MODELS`.
- **Gemini thinks before it answers.** Thinking cannot be switched off on Gemini 3 and counts as output, so a model that thinks a lot can use up an agent's 600 to 2,000 tokens before it writes. The defaults are the Flash-Lite models, which think least; for 3.8 and 3.6 Flash the profile asks for the lowest level each accepts (ADR-046).
- **Groq output-token cap (verified live 2026-11-10).** `qwen/qwen3.8-27b` has an output-token limit of 1,000 per minute, enforced against each request's `max_tokens` before any output is produced. A larger request is rejected with "Request too large", so requests are clamped to 1,000 (ADR-030). In practice this allows about one call per minute to this model. The recorded `full-campaign` runs took 4 to 10 minutes. This limit does not appear in the `x-ratelimit-*` headers.
- **Groq daily quota and the strong model (verified live 2026-11-10, ADR-032).**
  - **Daily quota.** The daily quota of 200,000 tokens is a rolling one. Together with 100 requests per day and model, a free-tier day supports only a handful of live full campaigns.
  - **Strong model.** `openai/gpt-oss-120b` returned 2,500 output tokens in one request (11 reasoning tokens at `reasoning_effort: low`), so it does not share qwen's 1,000-token output cap. Every agent whose answer can be longer than 1,000 tokens uses it (ADR-035), and the critic for texts that `qwen` wrote (ADR-059). It also has its own daily quota.
  - **Concurrency.** Groq requests are serialised (`max_concurrency` 1), because parallel requests under the output cap only displace each other.
- **A `QuotaExhausted` error is not the same as a `RateLimited` error.**
  - `RateLimited` (per minute): wait for `Retry-After` and retry, within bounds.
  - `QuotaExhausted` (per day or month, e.g. Cloudflare 3036, Groq TPD or RPD, Gemini RPD): do not retry; pause the run.

  Provider profiles carry the message patterns used to classify a response.

## Hosting

| Option | Free? | Key limits | Verdict |
| --- | --- | --- | --- |
| **Streamlit Community Cloud** | Yes, public apps only | About 0.078-2 CPU cores, 690 MB-2.7 GB RAM, up to 50 GB storage (Streamlit's figures as of Feb 2024). Sleeps after **12 h** without traffic and wakes when a visitor clicks. Secrets entered as TOML in settings, read with `st.secrets`. Default Python 3.12. Personal-data apps limited to personal, non-commercial use. | **Primary public demo host** |
| Streamlit Cloud filesystem persistence | No | Runtime files, including SQLite, are lost on restart (forum answer, **UNVERIFIED** in official docs) | Treat local storage as a throwaway cache |
| Streamlit Cloud second server (FastAPI) | No | Not supported, per a forum answer (**UNVERIFIED**) | FastAPI stays local or Docker (ADR-006) |
| **Hugging Face Spaces** | Static Spaces only | A new Gradio or Docker Space needs a paid plan, and Streamlit would need Docker | Excluded as a free host |
| **Cloudflare Workers** (Python, GA since 2026-09-21) | Yes | Free plan: **10 ms CPU per request**, 128 MB memory, 50 subrequests per invocation, 100,000 requests per day | Unsuitable for orchestration; at most a thin proxy. Not planned. |
| **Supabase** | Free plan | 500 MB database per project, 1 GB file storage, 5 GB egress, **pauses after 1 week of inactivity**, 2 free projects. Card requirement **UNVERIFIED**. | Optional persistence for self-hosters only; never required |
| **GitHub Pages** | Free for public repositories | Files only, no server and no headers of our own | The preview of the campaign app (ADR-068) |
| **GitHub Actions** | Free for public repositories | Standard runner limits | CI, offline gates only |

Sources:
- Streamlit: [Cloud](https://streamlit.io/cloud), [manage your app (resources, sleep)](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app), [secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management), [deploy](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), [terms](https://streamlit.io/deployment-terms-of-use)
- Supabase: [pricing](https://supabase.com/pricing), [billing](https://supabase.com/docs/guides/platform/billing-on-supabase)
- Hugging Face: [Spaces overview](https://huggingface.co/docs/hub/spaces-overview), [hardware](https://huggingface.co/docs/hub/spaces-gpus)
- Cloudflare: [Workers limits](https://developers.cloudflare.com/workers/platform/limits/), [Python Workers GA](https://blog.cloudflare.com/python-workers-ga/)

## Research sources

| Source | Free allowance | Card | Notable terms | Role |
| --- | --- | --- | --- | --- |
| **User-supplied sources** (pasted text, files, URLs) | Unlimited | No | The user is responsible for rights to the content | **Always available; the baseline** |
| **Direct URL fetch** (own code, `httpx`) | Unlimited | No | Honour `robots.txt`; no bypassing access controls | Default for user-supplied URLs |
| **Wikimedia / Wikipedia API** | 10 requests/min for requests identified only by IP; 200 requests/min for bots with a compliant User-Agent; at most 3 concurrent requests | No | A descriptive User-Agent with contact details is required; generic ones get 403 | Keyless background research |
| **Tavily** | 1,000 credits/month (basic search = 1 credit) | **No** | No reselling; no training competing models; no "automated decisions without human oversight" | **Optional search adapter (user's own key)** |
| **Jina Reader** | 20 requests/min without a key, more with a free key (its page's figures conflict) | No | Does not bypass anti-bot systems; you stay responsible for the fetched sites' terms | Optional extraction fallback (sends URLs to a third party, so off by default) |
| SearXNG (self-hosted) | Free, open source | No | JSON output must be enabled; upstream engines may block it | Optional adapter for self-hosters |
| Brave Search API | Monthly credits, but **needs a card to activate** | **Yes** | Storing results needs a plan with storage rights | **Excluded** (rule 2) |
| Google Custom Search JSON API | **Closed to new customers** (existing ones until 2027-01-01) | - | - | **Excluded** |
| Bing Search API | **Retired 2025-08-11** | - | - | **Excluded** |
| DuckDuckGo | No official full web-search API found | - | Stance on automated querying unclear | **Excluded** (no scraping) |
| Gemini Grounding with Google Search | Free only on older Flash models with daily caps; paid-only on newer models | No | Search Suggestions must be displayed; no caching; free-tier data use applies | **Excluded** (terms incompatible with the evidence store, and models are being retired) |

Sources:
- Tavily: [pricing](https://www.tavily.com/pricing), [credits](https://docs.tavily.com/documentation/api-credits), [terms](https://www.tavily.com/terms)
- Brave: [Search API](https://brave.com/search/api/), [quickstart](https://api-dashboard.search.brave.com/documentation/quickstart)
- Google: [Custom Search overview](https://developers.google.com/custom-search/v1/overview)
- Microsoft: [Bing Search API retirement](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)
- Wikimedia: [rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits), [User-Agent policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
- Jina: [Reader](https://jina.ai/reader/)
- SearXNG: [search API](https://docs.searxng.org/dev/search_api.html)
- Gemini: [pricing](https://aistudio.google.com/docs/pricing), [terms](https://aistudio.google.com/docs/terms)

**What is implemented (ADR-029):** Wikipedia is the default search tool (`CF_RESEARCH_TOOLS=wikipedia`), Tavily is opt-in with `TAVILY_API_KEY`, and user files and URLs are supplied with `--sources`. Jina Reader and SearXNG are not implemented.

**Default research configuration:**
- **Public demo:** user-supplied sources plus Wikipedia.
- **Local:** the same, plus Tavily if the user sets `TAVILY_API_KEY`.

When no source is available, agents run in labeled **assumptions mode** ([ARCHITECTURE.md](ARCHITECTURE.md#evidence-backed-research)).

## Where approved texts can go

Both are optional ([CONNECTORS.md](CONNECTORS.md)). Read in the documents for developers on 2026-12-30.

| Service | Free allowance | Role |
| --- | --- | --- |
| **Buffer** | 1 API key, 3 channels, 10 scheduled posts per channel; 150 requests in 15 minutes, 600 in 24 hours, and in 30 days 1,000 for each channel, at most 3,000 | Gets approved posts as drafts, or scheduled for their day, and says how they did |
| **Brevo** | 100 requests per hour for campaigns and senders | Gets approved emails as drafts, and says how they did |

If a service refuses a draft because of its limit (HTTP 429), the draft goes again after the pause that the service names. The app never changes a plan and buys nothing.

Sources: [Buffer](https://developers.buffer.com), [Brevo](https://developers.brevo.com)

### Requests for results

The page Results can ask both for the numbers of what was sent there ([RESULTS.md](RESULTS.md#buffer-and-brevo)). Drafts and results share the limits of the account, and so do all who use the server. So the app counts its requests for results, and has limits of its own:

| | Buffer | Brevo |
| --- | --- | --- |
| One answer takes | 1 request for up to 30 posts, 2 for up to 60 | 1 request for each email, at most 20 |
| From one API key or team | 10 requests an hour, and 15 in 24 hours where several of them share the server | 30 requests an hour |
| From the whole server | 30 requests in 24 hours | 60 requests an hour |

- **Why 30 a day.** With one channel, Buffer takes 1,000 requests in 30 days, and a counter in memory does not hold for so long. 30 days with 30 requests are 900. That leaves 100 for drafts, and more with more channels. A draft takes one request, and at least two more for the list of channels if that is older than two minutes. Opening the dialog asks for the same list.
- **Posts that are gone take more requests.** One of them empties the answer about all the others, so the app asks again without it, at most three times. It also looks at the channels once, which takes one request for the organizations and one for each of them. The worst case with one organization is 7 requests for up to 30 posts, and 8 for up to 60. The posts that were found gone are left out for a day after that.
- **After a failure that can pass**, such as a connection that broke, the app asks again, at most twice for one answer. These requests count too.
- **Over a limit of the app**, the service is not asked, and the page says how long to wait. If the service itself refuses a question, the page says that, and nothing is asked again by itself. Where several keys or teams share a server, one of them has half of the 30 requests of a day: with 10 an hour alone, three hours of one would be the day of all. Two can still use up the day together. The others then wait for results of Buffer, but drafts still go. Who has a server alone has all 30. A team and the key of the same campaigns count as one.
- **A restart forgets the count.** After it, the app can go over its own limits, and then those of the service hold.
- **UNVERIFIED:** whether a free account of Buffer gets the numbers of a post that is older than 31 days. The documents set this limit for sums over a period, and say nothing about single posts. They also do not say which network reports which number.

## Google Analytics

The page Results can ask the Google Analytics Data API ([RESULTS.md](RESULTS.md#google-analytics)). It is optional, and off until somebody sets it up. Read on 2026-12-30:

| What | Limit of a standard property |
| --- | --- |
| Core tokens for each property | 200,000 a day and 40,000 an hour |
| Core tokens for each project and property | 14,000 an hour |
| Requests at the same time | 10 for each property |
| Server errors | 10 an hour for each project and property |
| Requests whose answer can fall under thresholds | 120 an hour |

- Google writes that most requests take 10 tokens or fewer. **Get results** sends one, and one more for every further page of a long answer.
- An API key or a team can get results 30 times an hour, and all who use the server 100 times together, so that nobody uses up the quota for the others. Over that, Google is not asked, and the page says how long to wait. The further pages of a long answer are not counted, so answers of more than 10,000 rows can still use it up.
- After a server error the program asks at most twice more. When a quota is used up it does not ask again, and the page says so.
- **UNVERIFIED:** that a Google Cloud project needs no billing account for this API. The pages of the API name no price and ask for none, but it was not tried with a real project. Use a project without billing: then there can be no bill.

Source: [quotas of the Data API](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas).

## Modes of the public demo

| Mode | Provider | Key | Labeling | Limits |
| --- | --- | --- | --- | --- |
| **Demo** (default) | `FakeProvider` with the deterministic offline responder | None | Every output is marked **SIMULATED** | None needed |
| **Live, owner key** (opt-in: `CF_LIVE_OWNER_KEY`) | Groq (owner's free key from Streamlit secrets) | Owner's | Live-mode badge; Groq data-use notice | Per run, per session (3), per day (4) and concurrency (2); see [SECURITY.md](SECURITY.md#public-demo-and-live-mode) |
| **Live, visitor key** | Groq only (ADR-019, ADR-037) | Visitor's, kept only in session memory | Live-mode badge; Groq data-use notice | Per run and concurrency; key never logged or stored |

## Checking the facts again

- **When:** before a release that changes providers, limits or hosting, and when a live run meets a limit that this page does not list.
- **How:** update the tables above with the new date and sources, and record every change that affects behaviour in [DECISIONS.md](DECISIONS.md).
- **If a default service stops being free:** change its profile to `free_tier: false`. `FREE_ONLY` then refuses it.
