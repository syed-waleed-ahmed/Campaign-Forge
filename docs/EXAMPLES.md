# Examples

What Campaign Forge writes, and what the campaign app looks like. Each example says whether a model or
the simulated responder wrote it. The outputs are not edited.

- [Campaign reports](#campaign-reports)
- [The planner chooses a workflow](#the-planner-chooses-a-workflow)
- [Screenshots](#screenshots)

## Campaign reports

Both reports come from the workflow `full-campaign` with its 11 steps.

| Example | Written by | What it shows |
| --- | --- | --- |
| [Live campaign report](examples/full-campaign-live.md) | Gemini's free tier: `gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` as the critic. Run on 2026-12-29 with 18 model calls, 30,053 tokens and 129 s | The campaign "Summer commute", which the screenshots show too: research with cited evidence from Wikipedia, positioning, a channel plan with a budget that code divided, copy, ads, a social calendar, four emails, image prompts, a brand check, and what a person still has to verify |
| [Simulated campaign report](examples/full-campaign-simulated.md) | The offline responder (`CF_PROVIDER=fake`) | The same structure with illustrative text, for a brief without a brand. A run without a key writes this |

**The live texts are a draft.** They are plain and usable, but the three emails after the first say
little that is new, and nothing in the brief supports "sustainable" or "premium" in the positioning. The
report lists the statements that come from the model's own knowledge. In the campaign app, notes at each
text name what repeats and which words nobody gave.

**A text over a hard limit is left out.** Code refuses an ad that is longer than its platform allows,
such as 30 characters for a Google Ads headline, and asks for it once more. If it is still too long, the
ads that fit are kept and the report names the missing one with the reason. If too few fit, the report
names the whole step under "Not produced in this run".

### Make your own

This is the brief of the simulated example. Save it as `brief.json`:

```json
{
  "product_name": "EcoSip Reusable Bottle",
  "product_description": "An insulated stainless-steel bottle that keeps drinks cold for 24 hours and hot for 12. Leak-proof lid, lifetime warranty.",
  "target_audience": "eco-conscious young professionals who hike at weekends",
  "goal": "drive summer sales",
  "tone": "fresh, energetic, practical",
  "channels": ["instagram", "tiktok", "email", "google ads"]
}
```

```bash
campaign-forge execute full-campaign --brief brief.json                    # live, with a provider's key
CF_PROVIDER=fake campaign-forge execute full-campaign --brief brief.json   # simulated
campaign-forge execute auto --brief brief.json                             # the planner chooses the workflow
```

The campaign app downloads a campaign, with its brief and the newest version of every text, as Markdown,
JSON or HTML. It also has files of the ads, posts and emails for other tools.

## The planner chooses a workflow

`campaign-forge plan --brief brief.json --json` on Groq's free tier on 2026-11-11, with one model call
for each brief:

| Brief | Plan |
| --- | --- |
| The EcoSip brief above: four channels, "drive summer sales" | `full-campaign` with all 11 steps: "The brief requires a comprehensive multi-channel strategy ... fully supported by the full-campaign template" |
| Hiking socks, email only, "win back lapsed customers with a short welcome-back email series" | `email-sequence` with 4 steps: "The brief explicitly requests a short welcome-back email series ..." |

The planner can only choose a registered workflow and leave out optional steps. It never invents steps or
agents ([ADR-002](decisions/0002-deterministic-workflow-graph.md)). When its answer is not usable, fixed
rules choose, and the plan records that.

## Screenshots

The campaign app on 2026-12-30, with the campaign of the live report above. The second email was edited
by hand. Nothing else was changed.

### Assistant

Code noted that post 5 says nearly the same as post 3. The assistant proposes a change, and nothing
happens until someone presses Apply.

![The social calendar of a campaign with a note at post 5, and the assistant with a proposal to give that post a point of its own](images/app-assistant.jpg)

### Text

Every ad has a form with the limits of its platform and a preview. On the right are the key message, what
to check, the approval and the versions.

![The ads of a campaign in their form, with character counts, a preview, and the notes, approval and versions beside them](images/app-text.jpg)

### Comparison

The model had written that the bottle "fits right into your work bag", which the brief does not say. A
person changed it.

![Version 1 and version 2 of an email in one text: removed words are red and struck through, added words are green and underlined](images/app-compare.jpg)

### Launch check

What code finds in the newest version of the texts.

![The launch check of a campaign: two texts are not approved, eight checks passed and one was not made](images/app-launch.jpg)

### Calendar

The campaign has a first day, so the weeks have dates. The same posts and emails are also available as a
list.

![The calendar of a campaign: posts and emails by week](images/app-calendar.jpg)

### Strategy

Each claim of the research has a source or is called an assumption.

![The strategy page: findings of the research with their sources and assumptions](images/app-strategy.jpg)

### Texts of a campaign

All texts with their approval. At the side are the last run, the brand check and the downloads.

![The list of texts of a campaign with their approval, and the last run, the brand check and the downloads beside it](images/app-campaign.jpg)
