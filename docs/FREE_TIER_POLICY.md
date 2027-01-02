# Free-tier policy

Campaign Forge works without a paid subscription, a paid API or a credit card. This page has the rules for that, and
the limits of the free services behind it. The rules are stable. The limits change, so each has its date and source.

Contents:

- [Rules](#rules)
- [What `FREE_ONLY` guarantees, and what it cannot](#what-free_only-guarantees-and-what-it-cannot)
- [LLM providers](#llm-providers)
- [Hosting](#hosting)
- [Research sources](#research-sources)
- [Buffer and Brevo](#buffer-and-brevo)
- [Google Analytics](#google-analytics)
- [Check the facts again](#check-the-facts-again)

**How the facts were read.** They come from official documentation, pricing and terms pages, and from the consoles of
free accounts. Each section or row names its date. Where there is none, it is 2026-11-10. A fact that only other
sources have, or that the official pages contradict, is marked **UNVERIFIED**, and no limit in the code depends on it.

## Rules

1. **No paid service is ever required.** This covers models, search, databases, image generation, monitoring, hosting
   and frameworks.
2. **No credit card is needed.** A service that needs one to activate is not a default, and is documented as optional
   at most.
3. **Nothing costs money by itself.** The code never turns on billing, never upgrades a plan, and refuses providers
   without a free tier while `FREE_ONLY` is on.
4. **No provider or model is replaced silently.** A fallback is used only if the operator lists it, and every text
   records the provider and the model that wrote it
   ([ADR-010](decisions/0010-free-only-and-no-silent-substitution.md)).
5. **Retries have an end.** The program honours `Retry-After` and waits longer after each failure, up to a limit.
6. **A used-up quota pauses a run.** The finished steps stay, the user gets a clear message, and the run can go on later.
7. **Free quotas can change.** Limits are in the profiles of the providers
   (`src/campaign_forge/providers/profiles.py`). The budgets of the engine protect the user whatever a provider allows.
8. **The public preview sends nothing.** What a visitor types stays in the browser tab. Where a model is called, the
   provider may use the text ([data use](#data-use)); the page Settings and the plan of a campaign say so.
9. **CI makes no real model calls** ([ADR-017](decisions/0017-no-live-model-calls-in-ci.md)).

## What `FREE_ONLY` guarantees, and what it cannot

`CF_FREE_ONLY` is `true` by default. Campaign Forge then calls only providers whose profile is marked as free, and
refuses every other one before the first request, with the reason. OpenAI and an unknown address in `CF_BASE_URL`
count as not free. This covers the app, the API and every command. Only Python code that builds an `LLMClient` itself
is outside of it.

It cannot see two things:

- **Whether billing is on** for the account behind your key. If it is, the provider may charge for use above the free
  allowance. Use a key from an account **without a billing method**, or with a spend limit of zero.
- **Which models of a free provider cost money.** Without billing on the account, the provider refuses those itself.

## LLM providers

| Provider | Free without a card | Free limits | Read |
| --- | --- | --- | --- |
| **Groq** | Yes, the free plan | For each model: 10 requests a minute, 100 requests a day, 8,000 tokens a minute, 200,000 tokens a day. `qwen/qwen3.8-27b` may also write only 1,000 tokens a minute | In the console and the documentation, 2026-12-22 |
| **Google Gemini** (AI Studio) | Yes, without a billing account | For each model and project. Flash-Lite 3.5 and 3.1: 15 requests a minute, 250,000 input tokens a minute, 500 requests a day. Flash 3.8 and 3.6: 5 requests a minute, 20 a day. The day begins at midnight Pacific time | In the console of a new free project, 2026-12-29 |
| **Mistral** | Yes, the "Experiment" plan. The pricing page names monthly free credits instead | Requests a second, tokens a minute and tokens a month for each organization. The free plan has the lowest; the pages give no numbers that agree | 2026-11-10 |
| **Cloudflare Workers AI** | Yes, on the Workers Free plan | 10,000 Neurons a day, from 0:00 UTC. A Neuron is Cloudflare's unit for computing, and a request takes more or fewer of them depending on the model | 2026-11-10 |

| Provider | Models | Interface |
| --- | --- | --- |
| **Groq** | Defaults: `qwen/qwen3.8-27b`, and `openai/gpt-oss-120b` as the strong model. Also free: `openai/gpt-oss-20b`, `allam-2-7b` | `https://api.groq.com/openai/v1`. JSON mode verified live on 2026-11-10, strict JSON Schema on 2026-12-29 with `openai/gpt-oss-120b` |
| **Google Gemini** | Defaults: `gemini-3.5-flash-lite` writes, `gemini-3.1-flash-lite` is the critic. Also free: `gemini-3.8-flash` and `gemini-3.6-flash`, which were overloaded on 2026-12-29 | `https://generativelanguage.googleapis.com/v1beta/openai/`. JSON mode and JSON Schema verified live on 2026-12-29 with the defaults |
| **Mistral** | No default. Some models are paid, such as Devstral 2 | `https://api.mistral.ai/v1` |
| **Cloudflare Workers AI** | No default. On the free plan, a paid model answers with HTTP 403 (internal error 5035) | `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1` |

For a provider without a default, [name a model](CONFIGURATION.md#provider-and-model). Lists of free models change
often, so look at the page of the provider first.

### Data use

| Provider | What the provider may do with your text on the free tier |
| --- | --- |
| Groq | **UNVERIFIED.** Avoid confidential input |
| Google Gemini | It is used to improve Google products, and human reviewers may read it. For users in the EEA, Switzerland and the UK the terms of the paid services apply to their data. An app that is offered to users there may use only paid services |
| Mistral | **Conflicting.** The help centre says that data is used for training unless you opt out (Admin > Privacy). The documentation of the API says that it is not. Opt out |
| Cloudflare | **UNVERIFIED.** Avoid confidential input |

### How the program stays inside the limits

- **Groq is the default provider** ([ADR-019](decisions/0019-groq-as-the-live-default.md)). It needs no card, and no
  regional restriction was found. The terms of Google speak against Gemini as a default for everybody. Gemini is a good
  choice on your own computer or server.
- **Short and long answers go to different models at Groq.** It refuses a request to `qwen/qwen3.8-27b` that may write
  more than 1,000 tokens, so longer answers go to `openai/gpt-oss-120b`
  ([ADR-035](decisions/0035-cap-aware-routing.md)). Requests go out one at a time, because two at once exhaust this
  limit. A full campaign took 4 to 10 minutes there, and the quota of a day is enough for a handful. That quota counts
  the last 24 hours.
- **Requests to Gemini wait for their turn.** At most 15 requests to a Flash-Lite model and 5 to a Flash model start in
  65 seconds ([ADR-079](decisions/0079-waiting-for-the-provider-minute.md)). `CF_PROVIDER_REQUESTS_PER_MINUTE` replaces
  the number, for example on a paid tier. On 2026-12-31, a campaign made 16 calls in about two minutes and repeated five
  requests after HTTP 503.
- **Gemini thinks before it answers,** and this counts as output. The defaults are the models that think least; for
  Flash 3.8 and 3.6 the program asks for the lowest level that each accepts
  ([ADR-046](decisions/0046-gemini-default-models.md)).
- **A limit of a minute and a used-up quota are different errors.** After the first, the program waits as long as the
  provider says and asks again, within bounds. After the second, such as a daily limit of Groq or Gemini, or HTTP 429
  with the error 3036 at Cloudflare, it does not ask again and the run pauses.

### Sources for the providers

- Groq: [rate limits](https://console.groq.com/docs/rate-limits),
  [billing FAQs](https://console.groq.com/docs/billing-faqs),
  [structured outputs](https://console.groq.com/docs/structured-outputs)
- Gemini: [pricing](https://ai.google.dev/gemini-api/docs/pricing),
  [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits),
  [billing](https://aistudio.google.com/docs/billing), [terms](https://aistudio.google.com/docs/terms),
  [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai),
  [structured output](https://aistudio.google.com/docs/structured-output)
- Mistral: [pricing](https://mistral.ai/pricing/),
  [rate limits](https://help.mistral.ai/en/articles/698531-why-am-i-hitting-api-rate-limits-and-how-do-i-increase-them),
  [training opt-out](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training),
  [note on the Experiment plan](https://mistral.ai/news/mistral-vibe-2-0/)
- Cloudflare: [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/),
  [errors](https://developers.cloudflare.com/workers-ai/platform/errors/),
  [OpenAI compatibility](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)

## Hosting

| Option | Free | Limits | Use here |
| --- | --- | --- | --- |
| **Your own computer with Tailscale Funnel** (beta) | In every plan. The Personal plan has up to 6 users and is for non-commercial use only | The computer has to be on. Ports 443, 8443 and 10000. A bandwidth limit without a stated number. The name of the device goes into a public certificate log. Read on 2026-12-31 | [Opens the app to a small team](DEPLOYMENT.md#online-from-your-computer) |
| **GitHub Pages** | For public repositories | Files only, no server and no headers of our own | The [preview](DEPLOYMENT.md#the-preview-on-a-static-host) of the campaign app |
| **GitHub Actions** | For public repositories | Standard runner limits | CI, offline checks only |
| **Cloudflare Workers** (Python) | Yes | 10 ms of computing for each request, 128 MB memory, 50 further requests for each, 100,000 requests a day | Not used: too little for a run |
| **Hugging Face Spaces** | Static Spaces only | A new Gradio or Docker Space needs a paid plan | Not used |
| **Supabase** | Free plan | 500 MB database, 1 GB files, 5 GB traffic, 2 projects. **Pauses after a week without use.** Whether it needs a card is **UNVERIFIED** | Not used |

Sources:

- Tailscale: [Funnel](https://tailscale.com/kb/1223/funnel),
  [the `funnel` command](https://tailscale.com/kb/1311/tailscale-funnel),
  [HTTPS certificates](https://tailscale.com/kb/1153/enabling-https), [pricing](https://tailscale.com/pricing)
- Cloudflare: [Workers limits](https://developers.cloudflare.com/workers/platform/limits/),
  [Python Workers](https://blog.cloudflare.com/python-workers-ga/)
- Hugging Face: [Spaces overview](https://huggingface.co/docs/hub/spaces-overview),
  [hardware](https://huggingface.co/docs/hub/spaces-gpus)
- Supabase: [pricing](https://supabase.com/pricing),
  [billing](https://supabase.com/docs/guides/platform/billing-on-supabase)

## Research sources

The agents use your own sources, Wikipedia, and Tavily if you set its key
([ADR-029](decisions/0029-research-tools.md)). Without any source they write labelled assumptions.

| Source | Free allowance | Card | Terms that matter | Use here |
| --- | --- | --- | --- | --- |
| **Your sources** (text, files, web addresses) | No limit | No | You are responsible for the rights to the content | Always available |
| **Wikipedia** | 200 requests a minute with a User-Agent that names a contact, 10 without one; at most 3 at once | No | A generic User-Agent gets HTTP 403 | On by default (`CF_RESEARCH_TOOLS=wikipedia`) |
| **Tavily** | 1,000 credits a month; a basic search takes 1 | No | No reselling, no training of competing models, no "automated decisions without human oversight" | Off until you set `TAVILY_API_KEY` |

These are not used:

| Service | Why |
| --- | --- |
| Brave Search API | Needs a card to activate |
| Google Custom Search JSON API | Closed to new customers |
| Bing Search API | Retired on 2025-08-11 |
| DuckDuckGo | No official API for web search was found |
| Grounding with Google Search in Gemini | Paid on newer models, and its terms forbid to keep the results |
| Jina Reader | Would send the addresses to a third party. 20 requests a minute without a key |
| SearXNG on your own server | Not implemented. Search engines may block it |

Sources:

- Wikimedia: [rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits),
  [User-Agent policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)
- Tavily: [pricing](https://www.tavily.com/pricing),
  [credits](https://docs.tavily.com/documentation/api-credits), [terms](https://www.tavily.com/terms)
- Brave: [Search API](https://brave.com/search/api/),
  [quickstart](https://api-dashboard.search.brave.com/documentation/quickstart)
- Google: [Custom Search overview](https://developers.google.com/custom-search/v1/overview),
  [Gemini pricing](https://aistudio.google.com/docs/pricing), [Gemini terms](https://aistudio.google.com/docs/terms)
- Microsoft: [Bing Search API retirement](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)
- Jina: [Reader](https://jina.ai/reader/)
- SearXNG: [search API](https://docs.searxng.org/dev/search_api.html)

## Buffer and Brevo

Both are [optional](CONNECTORS.md). Read in the documents for developers on 2026-12-30.

| Service | Free allowance |
| --- | --- |
| **Buffer** | 1 API key, 3 channels, 10 scheduled posts for each channel. Requests: 150 in 15 minutes, 600 in 24 hours, and in 30 days 1,000 for each channel, at most 3,000 |
| **Brevo** | 100 requests an hour for campaigns and senders |

If a service refuses a draft because of its limit (HTTP 429), the draft goes again after the pause that the service
names. Sources: [Buffer](https://developers.buffer.com), [Brevo](https://developers.brevo.com).

### Requests for results

The page Results can [ask both for numbers](RESULTS.md#buffer-and-brevo). Drafts and results share the limits of the
account, and so do all who use the server. So the app has limits of its own for results:

| | Buffer | Brevo |
| --- | --- | --- |
| One answer takes | 1 request for up to 30 posts, 2 for up to 60 | 1 request for each email, at most 20 |
| From one API key or team | 10 requests an hour, and 15 in 24 hours if several of them share the server | 30 requests an hour |
| From the whole server | 30 requests in 24 hours | 60 requests an hour |

- **Why 30 a day.** With one channel, Buffer takes 1,000 requests in 30 days. 30 days with 30 requests are 900, which
  leaves 100 for drafts. A draft takes one request, and at least two more for the list of channels if that is older than
  two minutes.
- **Posts that are gone take more requests.** One of them empties the answer about all the others, so the app asks again
  without it, at most three times, and looks at the channels once. The worst case with one organization is 7 requests
  for up to 30 posts, and 8 for up to 60. Posts that are gone are left out for a day after that.
- **After a failure that can pass,** such as a broken connection, the app asks again, at most twice for one answer. These
  requests count too.
- **Over a limit of the app,** the service is not asked, and the page says how long to wait. Drafts still go.
- **A team and the key of the same campaigns** count as one. Who has a server alone has all 30 requests of a day.
- **A restart forgets the count.** After it, only the limits of the service hold until the count is full again.

## Google Analytics

The page Results can [ask the Google Analytics Data API](RESULTS.md#google-analytics). It is optional. Read on
2026-12-30 in the [quotas of the Data API](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas):

| What | Limit of a standard property |
| --- | --- |
| Core tokens for each property | 200,000 a day and 40,000 an hour |
| Core tokens for each project and property | 14,000 an hour |
| Requests at the same time | 10 for each property |
| Server errors | 10 an hour for each project and property |
| Requests whose answer can fall under thresholds | 120 an hour |

- **What one answer takes.** Google writes that most requests take 10 tokens or fewer. **Get results** sends one, and
  one more for every further 10,000 rows.
- **Limits of the app.** An API key or a team can get results 30 times an hour, and the whole server 100 times. Over
  that, Google is not asked, and the page says how long to wait. The further pages of a long answer are not counted.
- **After a server error** the program asks at most twice more. When a quota is used up, it does not ask again.
- **UNVERIFIED:** that a Google Cloud project needs no billing account for this API. Its pages name no price and ask for
  none, but it was not tried with a real project. Use a project without billing: then there can be no bill.

## Check the facts again

- **When:** before a release that changes providers, limits or hosting, and when a real run meets a limit that this page
  does not list.
- **How:** change the tables with the date and the source. Record a change that affects behaviour as a
  [decision](decisions/README.md).
- **If a default service stops being free:** set `free_tier` to `False` in its profile. `FREE_ONLY` then refuses it.
