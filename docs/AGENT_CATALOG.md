# Agent catalog

Every agent of the library: what it reads, what it writes, and the rules that it keeps. The workflow
templates that combine them are at the end. `campaign-forge agents list` prints the agents from the code,
and with `--json` everything that they declare.

- [Principles](#principles)
- [What an agent declares](#what-an-agent-declares)
- [The agents](#the-agents)
- [How agents work together](#how-agents-work-together)
- [Built-in workflow templates](#built-in-workflow-templates)

## Principles

1. **One agent for each output contract.** An agent exists only if it produces an artifact kind of its
   own. Variations of the same output, such as tone, length or platform, are parameters
   ([ADR-012](decisions/0012-agent-catalog-consolidation.md)).
2. **Facts about the outside world need evidence.** Agents that make claims about competitors, trends or
   an audience use the research tools and the user's sources. Without evidence they run in labeled
   **assumptions mode**. They never invent sources, figures about competitors, traffic or search volumes.
3. **An agent that needs data refuses to run without it.** `performance_analyst` writes no analysis
   without a CSV file of measured results. The workflow skips the step and says why.
4. **Code computes numbers, not the model.** The model rates, proposes and explains
   ([ADR-011](decisions/0011-numbers-are-computed-by-code.md)).
5. **An agent is done** when it has:
   - an `AgentSpec` with a rubric, and a versioned prompt;
   - a Pydantic output contract that carries its rules;
   - unit tests with `FakeProvider`: a good answer, a malformed one, a repair and a refusal;
   - an offline answer in `campaign_forge.evaluation.offline`;
   - an entry on this page.

## What an agent declares

`AgentSpec` in `campaign_forge/core/agent.py` is the contract of an agent, as data:

| Field | Meaning |
| --- | --- |
| `id` | Unique and stable, in snake case, for example `ad_copy` |
| `name`, `description`, `version`, `capabilities` | For the catalog |
| `category` | `research`, `strategy`, `content`, `seo`, `creative`, `analytics`, `quality`, `synthesis` or `legacy` |
| `prompt_version` | Raised with every change of the prompt; a test compares the prompts. Every artifact records it. |
| `inputs` | Named artifact kinds, required or optional. `fields` of an input names the parts that the agent reads, and it gets no others. |
| `output_kind` | The artifact kind that it returns. Its Pydantic model is in `campaign_forge.agents.schemas`. |
| `allowed_tools` | The tools that it may call, none by default. The run context refuses any other. |
| `model_class` | `small`, `standard` or `strong` |
| `provider` | An optional preferred provider |
| `limits` | `max_tokens` of an answer, `max_calls`, `timeout_s`, `max_repairs` |
| `rubric` | The criteria of a good result, for the catalog |

The library registers its agents in `campaign_forge/agents/library/__init__.py`. Another package adds
agents through the entry-point group `campaign_forge.agents`. The engine does not change when an agent is
added.

## The agents

In the column "Reads", `?` marks an input that is optional. "Brief" stands for the product, its
description, the audience and the goal, and for the further fields that the agent declares, such as tone,
channels, objective, key messages, exclusions or language. Agents use a model of the class `standard`
unless the text says otherwise.

### Research

Research agents search Wikipedia, Tavily or both (`CF_RESEARCH_TOOLS`) and read the user's own sources. A
note of the step says what was cut. Every claim carries its basis, and a cited claim must point at
evidence that was retrieved ([ARCHITECTURE.md](ARCHITECTURE.md#evidence-backed-research)).

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `audience_research` | brief, sources? | `research.audience@1` | Segments, personas, pain points, motivations and objections |
| `market_research` | brief, sources? | `research.market@1` | Dynamics of the category, trends and angles for the positioning |
| `competitor_research` | brief, sources? | `research.competitors@1` | Profiles of competitors that the brief, the sources or the evidence name, and of no others |

### Strategy

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `positioning` | brief, audience, market? | `strategy.positioning@1` | Positioning statement, value propositions, messaging pillars, a ladder from feature to benefit, and the proof that is needed |
| `marketing_strategist` | brief, positioning, audience? | `strategy.plan@1` | Objectives, KPIs, channel mix and phases. Code turns the proposed weights into shares that add up to 100%. |
| `brand_strategist` | brief?, audience?, sources? | `brand.profile@1` | Voice, tone words, values, always and never lists, preferred and banned terms, visual style. It works from a brief or from the text of the brand's website. |
| `planner` | brief, workflow options | `plan.workflow@1` | One workflow for a brief, the optional steps that it does not need, and the reason. Code accepts only what the model was offered. No template has it as a step: it answers for `plan`, `execute auto` and the button "Suggest a type". |
| `funnel_strategist` | brief, positioning?, audience?, brand? | `strategy.funnel@1` | Funnel stages with content, conversion points and metrics, and ideas for lead magnets |
| `growth_strategist` | brief, plan?, performance? | `strategy.growth@1` | A backlog of growth experiments. Code computes the scores (impact, confidence, ease) and the ranking. |

### Content

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `copywriter` | brief, positioning, audience?, brand? | `content.core_copy@1` | Tagline, primary message, headlines, body copy, call to action |
| `ad_copy` | brief, core copy, positioning?, brand? | `content.ads@1` | At most six ad variants, for the channels of the brief that sell ads. Code checks the character limits of each platform ([ADR-027](decisions/0027-platform-character-limits.md)). |
| `social_media` | brief, core copy, positioning?, brand? | `content.social@1` | Posts for the social networks of the brief, as a calendar. Code computes the weeks and the order. |
| `email_marketing` | brief, core copy, audience?, brand? | `content.email_sequence@1` | Subject, preview text, body, call to action and send day of each email |
| `landing_page` | brief, core copy, positioning?, audience?, brand? | `content.landing_page@1` | Hero, benefits, proof, FAQ, call to action. Testimonials and statistics are bracketed placeholders, which a person fills with real ones. |
| `product_description` | brief, core copy?, positioning?, brand? | `content.product_descriptions@1` | Title, short and long description, bullets, SEO title and meta description, within the limits of marketplaces |
| `repurposer` | brief, core copy?, sources?, brand? | `content.repurposed@1` | The core copy, or the user's own text, in other formats within the limits of each platform |
| `blog_writer` | brief, keywords?, SEO plan?, sources?, brand? | `content.article@1` | A long article: one call for the outline, then one for each section, so that each call fits the output cap of a free plan |
| `option_writer` | option request, brief, and what the writer of the text read | `content.options@1` | 2 to 5 versions of one part of a text, such as a subject line, to choose from. Code drops versions that repeat the text or each other, are over a limit or off brand. |

On request, the art director and the writers of this table change a text of their own or one part of it.
`blog_writer` and `option_writer` do not ([ADR-061](decisions/0061-change-one-text-on-request.md)).

The campaign app has one more agent, `campaign_assistant` (`assistant.reply@1`), which answers questions
about a campaign and proposes changes. It is not in the library, so no workflow can use it
([ADR-062](decisions/0062-assistant-proposes-user-applies.md)).

### SEO

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `keyword_research` | brief, sources? | `seo.keywords@1` | Seed keywords, search intent and topic clusters. Volumes come only from the user's CSV file with the columns `keyword` and `volume`. |
| `seo_content_planner` | brief, keywords | `seo.content_plan@1` | Content briefs with outlines and internal links. Code schedules one a week. |
| `seo_optimizer` | article?, sources?, keywords? | `seo.audit@1` | Checks of the title, meta description, headings, length and use of keywords, all by code, and then recommendations. It reads an article or the text of the user's own page. Model class `small`. |

### Creative

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `art_director` | brief, core copy, positioning?, brand? | `creative.visual_concepts@1` | Three to five visual concepts, each with an image prompt of one line |

### Analytics

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `performance_analyst` | sources, brief? | `analytics.performance@1` | Code computes CTR, CVR, CPC, CPA and ROAS from the user's CSV file, and the model explains them. Code reads the separator and the number format (`1,234.50` or `1.234,50`) from the whole file. The result names the part that it used of a file over 20,000 characters. |
| `experiment_designer` | brief, performance?, landing page? | `analytics.experiment_plan@1` | Hypotheses, variants and a primary metric. Code computes the sample size (two-sided test of two proportions, alpha 0.05, power 0.8). A baseline is labeled as an assumption unless it was measured. |
| `cro_advisor` | landing page | `analytics.cro@1` | A conversion checklist, computed by code, and changes in order of priority. Model class `small`. |

### Quality

All four use the model class `small`.

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `critic` | the text, brief?, brand?, sources? | `quality.review@1` | Reads up to 6,000 characters. Code runs its checks first, and a critical failure caps the score at 0.40. The model then answers yes/no questions for that kind of text, each with a quote, and code computes the score. |
| `fact_checker` | competitors?, market?, audience? | `quality.fact_check@1` | Compares each cited claim with its evidence: supported, partly supported or unsupported. Of a long source it reads the part that fits the claim. |
| `brand_consistency` | brand, and at least one text | `quality.brand_check@1` | Code counts banned and preferred terms and looks for required sentences. The model scores the tone and judges each "always" and "never" rule. The check passes with no banned term, no missing sentence, no broken rule and a tone score of at least 0.5. |
| `safety_reviewer` | at least one text | `quality.safety@1` | Flags risky claims for a person to check: health, finance, environment, superlatives, price reductions, time and stock, reviews, targeting. A flag of the model is kept only if its quote is in the text. Flags are not legal advice. |

`brand_consistency` and `safety_reviewer` read up to 8,000 characters. The flags that come from word
rules are computed for every text, also without `safety_reviewer`, in the languages that
[CLAIM_RULES.md](CLAIM_RULES.md) lists. For any other language the review says that only the model read
the texts.

### Synthesis

| Agent | Reads | Writes | What it does |
| --- | --- | --- | --- |
| `campaign_reporter` | brief, core copy, and every other result of a full campaign? | `report.campaign_brief@1` | The final document. The model writes the narrative in six required sections. Code adds the exact texts, the phrases that need proof, every model assumption, and a list of what the run did not produce. Model class `strong`. |

### Classic pipeline

| Agent | Reads | Writes |
| --- | --- | --- |
| `legacy.research` | brief | `legacy.research_summary@1` |
| `legacy.copywriter` | brief, research | `legacy.copy@1` |
| `legacy.art_director` | brief, research, copy | `legacy.image_prompts@1` |
| `legacy.manager` | brief, research, copy, image prompts | `legacy.final_brief@1` |

They are the steps of `classic-campaign` and of `CampaignWorkflow`
([ARCHITECTURE.md](ARCHITECTURE.md#the-classic-pipeline)). `legacy.manager` uses the model class
`strong`.

## How agents work together

- **Digests instead of full JSON.** An agent receives a compact digest of each artifact that it reads, so
  that a request stays within the tokens per minute of a free plan
  ([ADR-026](decisions/0026-agent-library-design.md)).
- **Contracts are code.** A violation, such as a Google headline of more than 30 characters or a post
  outside the calendar, becomes the text of the repair request.
- **One bad item does not lose the others.** If the repair does not correct an ad, a post or a repurposed
  piece, the ones that fit are kept and the rest are listed with the reason
  ([ADR-039](decisions/0039-items-over-a-hard-limit.md)).
- **The brand reaches every writer.** The writers use its voice, their contracts reject its banned terms,
  the art director follows its visual style, and the critic judges against it.
- **The critic is independent.** It uses another model than the writer if the provider has one
  ([ADR-059](decisions/0059-critic-on-another-model.md)).

The rule-based planner, the scheduler and the state machine are parts of the engine, not agents
([ARCHITECTURE.md](ARCHITECTURE.md#orchestration-engine)).

## Built-in workflow templates

The table names the agent of each step. The ids of the steps are shorter, such as `ads` for `ad_copy`;
`campaign-forge workflows show <id>` prints them. An arrow is the order, and `+` joins steps that do not
wait for each other. `*` marks a step that the critic reviews, with a threshold of 0.7 and one revision.
`?` marks a step that is optional: the run completes without it.

| Template | Steps |
| --- | --- |
| `full-campaign` | `audience_research` + `market_research` → `positioning` → `marketing_strategist` + `copywriter`\* → `ad_copy`\*? + `social_media`? + `email_marketing`? + `art_director`? → `brand_consistency`? → `campaign_reporter` |
| `classic-campaign` | `legacy.research` → `legacy.copywriter` → `legacy.art_director` → `legacy.manager` |
| `ad-pack` | `audience_research` → `positioning` → `copywriter`\* → `ad_copy`\* |
| `social-calendar` | `audience_research` → `positioning` → `copywriter`\* → `social_media`\* |
| `email-sequence` | `audience_research` → `positioning` → `copywriter`\* → `email_marketing`\* |
| `competitor-report` | `competitor_research` + `market_research` → `fact_checker` |
| `brand-kit` | `audience_research` → `brand_strategist` + `positioning` → `copywriter`\* → `brand_consistency` |
| `seo-content-pack` | `keyword_research` → `seo_content_planner` → `blog_writer` → `seo_optimizer` + `safety_reviewer` |
| `performance-review` | `performance_analyst`? → `experiment_designer` + `growth_strategist` |
| `product-launch` | `audience_research` → `positioning` → `copywriter`\* → `landing_page`\* + `funnel_strategist` + `email_marketing`? → `safety_reviewer` |
| `landing-page` | `audience_research` → `positioning` → `copywriter`\* → `landing_page`\* → `cro_advisor` + `experiment_designer`? + `safety_reviewer` |
| `content-repurpose` | `repurposer`\* → `safety_reviewer` |
| `ecommerce-campaign` | `audience_research` → `positioning` → `copywriter`\* → `product_description`\* + `ad_copy`? + `social_media`? + `email_marketing`? → `safety_reviewer` |
| `b2b-campaign` | `audience_research` + `market_research` → `positioning` → `marketing_strategist` + `copywriter`\* → `landing_page`\* + `email_marketing`? + `funnel_strategist` → `safety_reviewer` |

Conditions decide three of the optional steps. `email_marketing` runs in `full-campaign` and
`ecommerce-campaign` only if email is a channel of the brief. `brand_consistency` runs in `full-campaign`
only if a brand is given, and `performance_analyst` only if there are sources.

Every template needs a brief. What else it takes, and what a run may use at most:

| Template | Sources | Brand | Model calls | Tokens | Time |
| --- | --- | --- | --- | --- | --- |
| `full-campaign` | Optional | Optional | 40 | 150,000 | 60 min |
| `classic-campaign` | - | - | 20 | 100,000 | 30 min |
| `ad-pack`, `social-calendar`, `email-sequence` | Optional | Optional | 20 | 60,000 | 30 min |
| `competitor-report` | Optional | - | 20 | 60,000 | 30 min |
| `brand-kit` | Optional | Makes its own | 20 | 60,000 | 30 min |
| `seo-content-pack` | Optional | Optional | 25 | 80,000 | 40 min |
| `performance-review` | Optional | - | 15 | 40,000 | 20 min |
| `product-launch` | Optional | Optional | 30 | 100,000 | 60 min |
| `landing-page` | Optional | Optional | 25 | 80,000 | 50 min |
| `content-repurpose` | Required | Optional | 10 | 30,000 | 20 min |
| `ecommerce-campaign` | Optional | Optional | 35 | 120,000 | 60 min |
| `b2b-campaign` | Optional | Optional | 40 | 150,000 | 60 min |

`full-campaign` and `competitor-report` run up to two steps at a time, the others one. No built-in
template has an approval gate; a custom workflow can have one. The JSON that `workflows show` prints is a
starting point for one.
