# Example gallery

What Campaign Forge produces, from real runs. Each example says whether a real model or the simulated responder wrote it. Nothing here is edited for effect.

## Example outputs

Both examples come from the same `full-campaign` workflow (11 steps). This is the brief of the simulated one:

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

| Example | Written by | What it shows |
| --- | --- | --- |
| [Live campaign brief](examples/full-campaign-live.md) | **Gemini's free tier**: `gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` as the critic. Run on 2026-12-29: 18 model calls, 30,053 tokens, 129 s. | The report of the campaign "Summer commute", which the screenshots below show too: audience and market research with cited Wikipedia evidence, positioning, a channel plan with shares and a budget computed by code, reviewed copy and ads, a social calendar, four emails, image prompts, the brand check, and what still has to be verified. |
| [Simulated campaign brief](examples/full-campaign-simulated.md) | The deterministic offline responder (`CF_PROVIDER=fake`) | The same structure with illustrative text, for a brief without a brand. This is what a run without a key writes. |

**What the live example also shows.** The texts are usable and plain, and they are a draft. The three emails after the first say little that is new, and nothing in the brief supports "sustainable" or "premium" in the positioning. The report lists the statements that came from the model's own knowledge. In the campaign app, notes at each text name what repeats and which words nobody gave.

**When a model misses a limit**, such as the 30 characters of a Google Ads headline, code refuses the ad and asks for it once more. If it is still too long, the ads that fit are kept, and the report lists the one that was left out with the reason (ADR-039). If too few fit, the report names the whole step under "Not produced in this run".

To produce your own:

```bash
campaign-forge execute full-campaign --brief brief.json      # live, with the key of a provider
CF_PROVIDER=fake campaign-forge execute full-campaign --brief brief.json   # simulated
campaign-forge execute auto --brief brief.json                # the planner chooses the workflow
```

The campaign app downloads a campaign, with its brief and the newest version of every text, as Markdown, JSON or HTML, and the ads, posts and emails as files for other tools.

## The planner choosing a workflow (live)

`campaign-forge plan --brief ... --json` on Groq's free tier, 2026-11-11, one call each:

| Brief | Plan |
| --- | --- |
| The EcoSip brief above: four channels, "drive summer sales" | `full-campaign`, all 11 steps: "The brief requires a comprehensive multi-channel strategy ... fully supported by the full-campaign template" |
| Hiking socks, email only, "win back lapsed customers with a short welcome-back email series" | `email-sequence`, 4 steps: "The brief explicitly requests a short welcome-back email series ..." |

The planner can only choose a registered template and switch off optional steps. It never invents steps or agents (ADR-002). On any problem it falls back to deterministic rules, and the plan records the fallback.

## Screenshots

### The campaign app

Taken on 2026-12-30 with a campaign that `gemini-3.5-flash-lite` had written the day before on the free tier (18 model calls, 30,053 tokens, 129 s). The second email was edited by hand. Nothing else was changed.

**The assistant.** Code noted that post 5 says nearly the same as post 3. The assistant proposes a change, and nothing happens until someone presses Apply.

![The assistant](images/app-assistant.jpg)

**A text.** Every ad has a form with the limits of its platform and a preview. On the right: where the key message stands, what to check, the approval and the versions.

![A text](images/app-text.jpg)

**A comparison.** The model had written that the bottle "fits right into your work bag", which the brief does not say.

![A comparison](images/app-compare.jpg)

**The launch check.** What code finds in the newest version of the texts.

![The launch check](images/app-launch.jpg)

**The calendar.** The campaign has a first day, so the weeks have dates. The same as a list is one click away.

![The calendar](images/app-calendar.jpg)

**The strategy.** Each claim of the research has a source or is called an assumption.

![The strategy](images/app-strategy.jpg)

**The texts of the campaign**, with their approval, and at the side the last run, the brand check and the downloads.

![The texts](images/app-campaign.jpg)
