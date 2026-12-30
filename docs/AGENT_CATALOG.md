# Agent catalog

Every agent of the library: what it returns, what it reads, and the rules it keeps. The built-in workflow templates that combine them are [below](#built-in-workflow-templates). `campaign-forge agents list` prints them from the code, and with `--json` everything that an agent declares.

- [Principles](#principles)
- [What an agent declares](#what-an-agent-declares)
- [The agents](#the-agents)
- [How agents work together](#how-agents-work-together)
- [Built-in workflow templates](#built-in-workflow-templates)
- [Agent names of the project brief](#agent-names-of-the-project-brief)

## Principles

1. **One agent per distinct output contract.** An agent exists only if it produces its own artifact kind. Variations of the same output (tone, length, platform) are parameters, not new classes (ADR-012).
2. **Facts about the outside world need evidence.** Agents that make claims about competitors, trends or an audience use the research tools. Without evidence they run in labeled **assumptions mode**, and they never invent sources, competitor metrics, traffic or keyword volumes.
3. **Agents that need data refuse to run without it.** `performance_analyst` does not write an analysis without a CSV of measured results; a workflow then skips the step and says why.
4. **Numbers are computed by code, not by the model** (ADR-011). The model rates, proposes and explains; it does not calculate.
5. **Definition of done for an agent:** an `AgentSpec`, a versioned prompt, a Pydantic output contract with its rules, unit tests with `FakeProvider` (a good answer, a malformed one, a repair, a refusal), an offline answer in `campaign_forge.evaluation.offline`, a rubric, and an entry here.

## What an agent declares

```text
id                 snake_case, unique, stable          e.g. "ad_copy"
name, description  catalog metadata
version            semantic version of the agent
prompt_version     raised on every prompt change; a test compares the prompts
category           research | strategy | content | seo | creative | analytics | quality | synthesis | legacy
capabilities       tags shown in the catalog
inputs             named artifact kinds, required or optional, with the fields that are read
output_kind        artifact kind; its Pydantic model is in campaign_forge.agents.schemas
allowed_tools      tool allowlist (default: none)
model_class        small | standard | strong
provider           optional preferred provider
limits             max_tokens, max_calls, timeout_s, max_repairs
rubric             criteria of a good result, for the catalog
```

The library registers its agents in `campaign_forge/agents/library/__init__.py`. Other packages use the `campaign_forge.agents` entry-point group. The engine does not change when an agent is added.

## The agents

### Research

These agents search Wikipedia, Tavily or both (`CF_RESEARCH_TOOLS`) and read the user's own sources: all of them together have 6,000 bytes of a request, with their titles and the first 200 characters of an address, and a note of the step says what was cut (ADR-071). Every claim carries its basis, and a cited claim must point at evidence that was really retrieved (ADR-029).

| Agent | Output | What it does |
| --- | --- | --- |
| `audience_research` | `research.audience@1` | Segments, personas, pain points, motivations and objections |
| `market_research` | `research.market@1` | Category dynamics, trends and positioning angles |
| `competitor_research` | `research.competitors@1` | Competitor profiles, covering only competitors named in the brief, the sources or the evidence |

### Strategy

| Agent | Output | What it does |
| --- | --- | --- |
| `positioning` | `strategy.positioning@1` | Positioning statement, value propositions, messaging pillars, a ladder from feature to benefit, proof points needed |
| `marketing_strategist` | `strategy.plan@1` | Objectives, KPIs, channel mix and phases. Code turns the proposed weights into effort shares that add up to 100%. |
| `brand_strategist` | `brand.profile@1` | Voice, tone words, values, always and never lists, preferred and banned terms, visual style. It works from a brief, or from the text of the brand's website. Saved to memory with `memory brand save --run`. |
| `planner` | `plan.workflow@1` | One workflow for a brief, the optional steps that it does not need, and the reason. Code accepts only a workflow and steps that the model was offered. A step with a condition is not among them: the workflow leaves it out by itself. It answers for the button "Suggest a type", `plan` and `execute auto`; no template has it as a step (ADR-072). |
| `funnel_strategist` | `strategy.funnel@1` | Funnel stages with content, conversion points and metrics, and lead-magnet ideas |
| `growth_strategist` | `strategy.growth@1` | A backlog of growth experiments. Code computes the ICE scores and the ranking. |

### Content

| Agent | Output | What it does |
| --- | --- | --- |
| `copywriter` | `content.core_copy@1` | Tagline, primary message, headlines, body copy, call to action |
| `ad_copy` | `content.ads@1` | Ad variants for the channels of the brief that sell ads, at most six (ADR-058). Code checks each platform's character limits (ADR-027). |
| `social_media` | `content.social@1` | Posts for the social networks of the brief in a calendar (ADR-058). Code computes the weeks and the order. |
| `email_marketing` | `content.email_sequence@1` | Subject, preview text, body, call to action and send day of each email |
| `landing_page` | `content.landing_page@1` | Hero, benefits, proof, FAQ, call to action. The agent may write testimonials and statistics only as bracketed placeholders; a person puts the real ones there. |
| `product_description` | `content.product_descriptions@1` | Title, short and long descriptions, bullets, SEO title and meta description within marketplace limits |
| `repurposer` | `content.repurposed@1` | The core copy, or the user's own text, in other formats within each platform's limits |
| `blog_writer` | `content.article@1` | A long article: one call for the outline, then one per section, so each call fits a free tier's output cap |
| `option_writer` | `content.options@1` | 2 to 5 versions of one part of a text, such as a subject line or an ad, to choose from. Code drops the ones that say the same as the text or each other, are over a limit or off brand (ADR-061). |

A person can ask every agent of this table except `blog_writer` and `option_writer`, and the art director, to change its text or one part of it (ADR-061).

The campaign app has one more agent, `campaign_assistant` (`assistant.reply@1`). It answers questions about a campaign and proposes changes that the user applies (ADR-062). It is not in the library, so no workflow can use it.

### SEO

| Agent | Output | What it does |
| --- | --- | --- |
| `keyword_research` | `seo.keywords@1` | Seed keywords, search intent and topic clusters. Volumes come only from the user's CSV (`keyword`, `volume`). |
| `seo_content_planner` | `seo.content_plan@1` | Content briefs with outlines and internal links, scheduled one per week by code |
| `seo_optimizer` | `seo.audit@1` | On-page checks computed by code (title, meta description, headings, length, keyword use), then recommendations. Reads an article or the user's own page text. |

### Creative

| Agent | Output | What it does |
| --- | --- | --- |
| `art_director` | `creative.visual_concepts@1` | Three to five visual concepts, each with a single-line image prompt |

### Analytics

| Agent | Output | What it does |
| --- | --- | --- |
| `performance_analyst` | `analytics.performance@1` | Code computes CTR, CVR, CPC, CPA and ROAS from the user's CSV; the model explains them. The separator and the number format (`1,234.50` or `1.234,50`) are read from the whole file, and the result names the part it used of a file over 20,000 characters. |
| `experiment_designer` | `analytics.experiment_plan@1` | Hypotheses, variants and a primary metric. Code computes the sample size (two-sided test of two proportions, alpha 0.05, power 0.8). A baseline is labeled as an assumption unless it comes from measured rates. |
| `cro_advisor` | `analytics.cro@1` | A conversion checklist for a landing-page artifact, computed by code, and prioritised changes |

### Quality

| Agent | Output | What it does |
| --- | --- | --- |
| `critic` | `quality.review@1` | Reads the deliverable, up to 6,000 characters; a note says when it was cut. Runs the deterministic checks first; a critical failure caps the score at 0.40. The model then answers yes/no questions about that kind of text, each with a quote, and code computes the score from the answers. The critic uses another model than the writer if the provider has one (ADR-059). |
| `fact_checker` | `quality.fact_check@1` | Compares each cited claim with its evidence: supported, partly supported or unsupported. Of a long source it reads the part that fits the claim. |
| `brand_consistency` | `quality.brand_check@1` | Code counts banned and preferred terms in every content field and looks for the required sentences. One model call scores the tone and judges each "always" and "never" rule with a reason. The check passes with no banned term, no missing sentence, no broken rule and a tone score of at least 0.5. |
| `safety_reviewer` | `quality.safety@1` | Flags risky claims (health, finance, environment, superlatives, price reductions, time and stock, reviews, targeting) for a person to check. A model's flag is kept only if its quote appears in the deliverable. The rule-based flags also run without this agent, on every content deliverable, in the languages that have [word rules](CLAIM_RULES.md). For any other language the review says that only the model read the texts. Flags are not legal advice. |

### Synthesis

| Agent | Output | What it does |
| --- | --- | --- |
| `campaign_reporter` | `report.campaign_brief@1` | The final document. The model writes the narrative in six required sections; code adds the exact deliverables, the phrases in them that need proof, every model assumption, and a list of what the run did not produce. |

### The classic pipeline

`legacy.research`, `legacy.copywriter`, `legacy.art_director` and `legacy.manager` are the four agents of the `classic-campaign` template and of `CampaignWorkflow` ([ARCHITECTURE.md](ARCHITECTURE.md#the-classic-pipeline)).

## How agents work together

See ADR-026 and ADR-027 for the reasons.

- **Digests, not full JSON.** An agent receives a compact digest of each upstream artifact, so that a request stays inside a free tier's tokens per minute.
- **Contracts are code.** An output contract carries its own rules. A violation, such as a Google headline over 30 characters or a post outside the calendar, becomes the exact text of the repair request.
- **One bad item does not lose the others.** If a repair does not correct an ad, a post or a repurposed piece that is over a hard limit or uses a banned term, the ones that fit are kept and the rest are listed with the reason (ADR-039).
- **Brand profile.** Every content template accepts a brand and hands it to every agent that writes or draws. The writers use its voice, their contracts reject its banned terms, the art director follows its visual style, and the critic judges against it.

The rule-based planner, the scheduler and the state machine are parts of the engine, not agents ([ARCHITECTURE.md](ARCHITECTURE.md)).

## Built-in workflow templates

An arrow is the order, `||` means that the steps do not depend on each other, and `*` marks a step the critic reviews. `full-campaign` and `competitor-report` run two steps at a time, the other templates one. `email_marketing` runs in `full-campaign` and `ecommerce-campaign` only if email is a channel of the brief. `classic-campaign` takes only a brief, `content-repurpose` needs your own text, and the others accept your own sources as an option.

| Template | Steps |
| --- | --- |
| `full-campaign` | (`audience_research` \|\| `market_research`) -> `positioning` -> (`marketing_strategist` \|\| `copywriter`*) -> (`ad_copy`* \|\| `social_media` \|\| `email_marketing` \|\| `art_director`) -> `brand_consistency` (if a brand is given) -> `campaign_reporter` |
| `classic-campaign` | `legacy.research` -> `legacy.copywriter` -> `legacy.art_director` -> `legacy.manager` |
| `ad-pack` | `audience_research` -> `positioning` -> `copywriter`* -> `ad_copy`* |
| `social-calendar` | `audience_research` -> `positioning` -> `copywriter`* -> `social_media`* |
| `email-sequence` | `audience_research` -> `positioning` -> `copywriter`* -> `email_marketing`* |
| `competitor-report` | (`competitor_research` \|\| `market_research`) -> `fact_checker` |
| `brand-kit` | `audience_research` -> `brand_strategist`, `positioning` -> `copywriter`* -> `brand_consistency` |
| `seo-content-pack` | `keyword_research` -> `seo_content_planner` -> `blog_writer` -> (`seo_optimizer` \|\| `safety_reviewer`) |
| `performance-review` | `performance_analyst` (if there is data) -> (`experiment_designer` \|\| `growth_strategist`) |
| `product-launch` | `audience_research` -> `positioning` -> `copywriter`* -> `landing_page`*, `funnel_strategist`, `email_marketing` -> `safety_reviewer` |
| `landing-page` | `audience_research` -> `positioning` -> `copywriter`* -> `landing_page`* -> `cro_advisor`, `experiment_designer`, `safety_reviewer` |
| `content-repurpose` | `repurposer`* -> `safety_reviewer` |
| `ecommerce-campaign` | `audience_research` -> `positioning` -> `copywriter`* -> `product_description`*, `ad_copy`, `social_media`, `email_marketing` -> `safety_reviewer` |
| `b2b-campaign` | (`audience_research` \|\| `market_research`) -> `positioning` -> `marketing_strategist`, `copywriter`* -> `landing_page`*, `email_marketing`, `funnel_strategist` -> `safety_reviewer` |

The studios of the Streamlit app (Research, Strategy, Content, SEO, Creative, Social, Analytics) are entry points that pre-select these templates (ADR-018).

## Agent names of the project brief

The brief this project started from named more agents than the library has. Names that would return the same artifact became one agent (ADR-012). Names not listed here map directly, for example `AdCopyAgent` to `ad_copy`.

| Name in the brief | Agent |
| --- | --- |
| TrendResearchAgent | `market_research` |
| ProductResearchAgent | `positioning` |
| BrandIdentityAgent | `brand_strategist` |
| VisualPromptAgent | `art_director` |
| SEOAuditAgent, ContentOptimizationAgent | `seo_optimizer` |
| CampaignAnalyticsAgent, PerformanceReviewAgent | `performance_analyst` |
| A/BTestingAgent | `experiment_designer` |
| ConversionOptimizationAgent | `cro_advisor` |
| ContentQualityAgent, CreativeReviewAgent, Reviewer Agent | `critic` |
| Planner Agent | `planner` |
