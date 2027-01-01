# HTTP API

Campaign Forge's FastAPI service runs the same workflows as the CLI and the web apps. `/api/v1` starts and reads single runs. `/api/v2` is for campaigns that you keep working on ([below](#campaigns-apiv2)); the campaign app uses it. Requests are authenticated with API keys and limited per key. Runs execute in the background: you start one, then poll it. The full schema is in [openapi.json](openapi.json). A running server also serves it at `/openapi.json` and as interactive docs at `/docs`, whose code the browser loads from jsDelivr in one checked version.

## Run it

```bash
pip install -e ".[api]"
export CF_API_KEYS=dev-key-0123456789          # comma-separated; each key is its own tenant
export CF_PROVIDER=fake                        # optional: simulated, no provider key needed
python -m campaign_forge.api --port 8000       # or: uvicorn campaign_forge.api.app:create_app --factory
```

With Docker, using SQLite on a named volume. The image also serves the campaign app at `/`:

```bash
CF_API_KEYS=dev-key-0123456789 docker compose up --build
```

The compose file binds to `127.0.0.1` only. Put a TLS-terminating proxy in front before exposing the service. To smoke-test any running server:

```bash
python scripts/api_smoke.py http://127.0.0.1:8000 dev-key-0123456789
```

## Endpoints

All of these paths except `/health` require the `X-API-Key` header.

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /health` | Liveness check. No key needed. | 200 |
| `GET /api/v1/agents` | Every registered agent: inputs, output kind, model class | 200 |
| `GET /api/v1/agents/{agent_id}` | One agent, including its rubric and limits | 200 |
| `POST /api/v1/campaigns` | Start a built-in workflow (default `full-campaign`) on a brief | 202 |
| `GET /api/v1/campaigns/{campaign_id}` | The run, plus its brief and report Markdown | 200 |
| `GET /api/v1/workflows` | The built-in templates, plus your own workflows | 200 |
| `POST /api/v1/workflows` | Store a custom workflow definition (validated) | 201 |
| `DELETE /api/v1/workflows/{id}` | Delete a custom workflow of yours. Its runs stay. | 204 |
| `GET /api/v1/workflows/{workflow_id}` | A definition, as JSON | 200 |
| `POST /api/v1/workflows/{workflow_id}/run` | Start any workflow you can see | 202 |
| `GET /api/v1/executions` | Your runs, newest first. `limit` (1-500) and `offset` give pages; the header `X-Total-Count` has the number of all runs, and `X-Unreadable-Count` how many stored ones cannot be read | 200 |
| `GET /api/v1/executions/{execution_id}` | Status, steps, usage, outputs with claims and evidence | 200 |
| `POST /api/v1/executions/{execution_id}/resume` | Continue a paused, failed or interrupted run | 202 |
| `POST /api/v1/executions/{execution_id}/cancel` | Cancel a run | 200 |
| `POST /api/v1/executions/{execution_id}/approve` | Approve, edit or reject a step that waits for a human ([below](#approving-a-step)) | 202 |
| `GET /api/v1/providers` | Supported providers; keys appear only as configured or not | 200 |
| `GET /api/v1/system/status` | Version, mode, provider, limits, active runs | 200 |

A run request carries:
- the `brief` (required);
- an optional `brand` profile. Every writer uses its voice, and its banned terms are refused in all content;
- optional `sources`: your own documents, which research agents cite;
- optional `skip_steps` (optional steps only);
- optional `max_llm_calls`, `max_total_tokens` and `max_wall_seconds`. These can only *lower* the workflow's limits, never raise them.

An execution reports `"status": "starting"` until its first checkpoint is saved, and `"failed"` if it stopped before that.

### Approving a step

While a run waits, the execution lists what a person has to decide on in `awaiting_approval`, by step id: the deliverable as Markdown and as `data`.

```json
{"step_id": "ads", "approved": true, "comment": "Shorter headline", "edited_data": {"variants": ["..."]}}
```

- Without `edited_data`, the deliverable is used as it is. With `"approved": false`, the run is cancelled.
- `edited_data` is the whole `data` object with your changes. It must meet the contract that the agent had to meet: field names, character limits, evidence ids that exist, and none of the brand's banned terms.
- An edit that breaks the contract gets 422 `invalid_edit`, with every problem in `details`. The run keeps waiting, so you can correct it and send it again.

## Campaigns: `/api/v2`

A campaign keeps its brief, its runs and every version of its texts. These endpoints take the same `X-API-Key`, or the cookie of a [browser session](#browser-sessions). What a member of a team may use depends on the [role](#members-of-a-team).

| Method and path, below `/api/v2` | What it does | Success |
| --- | --- | --- |
| `GET /campaign-types` | What a campaign can be, and which texts each type writes | 200 |
| `POST /campaign-types/suggestions`, `GET /campaign-types/suggestions/{id}` | A type that a model suggests for a complete `brief`, and the reason. Usually one call, and a second one if the first answer cannot be read. No campaign changes. | 202, 200 |
| `GET /brief-options` | The objectives, currencies and languages that a brief can name | 200 |
| `GET /campaigns` | A page of your campaigns. `search`, `status`, `workflow` and `archived` filter; `sort` is `updated`, `name` or `created`. `next` in the answer is the `cursor` of the next page. | 200 |
| `GET /attention` | The campaigns that wait for you, and why. Most urgent first. | 200 |
| `POST /campaigns` | Save a new campaign. The brief may have gaps. | 201 |
| `GET /campaigns/{id}` | Brief, last run and the newest version of each text | 200 |
| `PATCH /campaigns/{id}` | Change the name, the type, the brief, the dates, the skipped steps, the brand or the audience. Needs `revision`. | 200 |
| `POST /campaigns/{id}/duplicate` | A new draft with the same settings, sources and facts and, with `texts`, the newest texts. The landing page comes along; dates, targets, results, approvals and the log do not. | 201 |
| `POST /campaigns/{id}/archive`, `/unarchive` | Hide the campaign from the table, or show it again | 200 |
| `GET /campaigns/{id}/extent` | What a deletion would remove: texts, versions, runs, imported files and messages to the assistant | 200 |
| `DELETE /campaigns/{id}` | Delete the campaign with all of that. 409 while a run is active. | 204 |
| `GET /campaigns/{id}/plan` | The steps, texts, model calls and limits of a run with this brief. Calls no model. `?fresh=true` for everything again, `?only=email` for one text again. | 200 |
| `POST /campaigns/{id}/generate` | Approve the plan of `revision` and start the run. Takes `fresh` and `only` like the plan, and its `expected_calls`. | 202 |
| `POST /campaigns/{id}/resume`, `/cancel` | Continue or cancel the last run | 202, 200 |
| `GET /campaigns/{id}/run` | The last run alone: its status, its steps, and the names of the texts that are finished | 200 |
| `GET /campaigns/{id}/strategy` | Audience, market, competitors and positioning from the newest run that has them, each claim with its basis and sources, and the marketing plan | 200 |
| `GET /campaigns/{id}/export?format=md` | The brief and the newest version of every text, as a `md`, `html` or `json` file | 200 |
| `GET /campaigns/{id}/content/{item}` | A text as `data` and as HTML, with its limits. `?version=N` for an older one. `critic` says whether the score of the critic of its run reached the limit, and where the review is. It is empty for a version that no critic read, such as one that a person wrote. | 200 |
| `GET /campaigns/{id}/content/{item}/versions` | Every version, newest first | 200 |
| `POST /campaigns/{id}/content/{item}/versions` | Save an edit as a new version. Needs `base_version` and the whole `data`. | 201 |
| `POST /campaigns/{id}/content/{item}/check` | What to check in a `data` that is not saved, and why it would be refused. Stores nothing and calls no model. | 200 |
| `POST .../versions/{n}/restore` | Make an old version the newest one, as a copy. Needs `base_version`. | 201 |
| `GET .../compare?old=1&new=2` | What changed, field by field and word by word | 200 |
| `GET /campaigns/{id}/facts` | The fact sheet, the figures in the brief, and for each fact what still has an older value: `old_texts` and `old_brief` | 200 |
| `POST /campaigns/{id}/facts` | Add a fact. `replaces` names an older value to look for. | 201 |
| `PUT`, `DELETE /campaigns/{id}/facts/{fact}` | Change or remove a fact. Needs `revision`. | 200 |
| `POST /campaigns/{id}/facts/{fact}/replace` | Put the new value into one text, as a new version. Needs `revision`, `content_id` and `base_version`. | 201 |
| `POST /campaigns/{id}/facts/{fact}/replace-in-brief` | Put the new value into the brief. Needs `revision` and `campaign_revision`. The texts that depend on it are then `outdated`, until you approve them again. | 200 |
| `GET /campaigns/{id}/sources` | The texts that the research reads as evidence, how much of each one it reads, and which steps do | 200 |
| `POST /campaigns/{id}/sources` | Add one: `title` and `text`, and if you like `url` and `dated` | 201 |
| `PUT`, `DELETE /campaigns/{id}/sources/{source}` | Change or remove one. Needs `revision`, which `DELETE` takes as a query. | 200 |
| `POST /campaigns/{id}/content/{item}/accepted` | Mark the words of a note as right. `DELETE .../accepted/{mark}` takes it back. | 201, 200 |
| `POST /campaigns/{id}/content/{item}/approval` | Approve the newest version. Needs `version`. `DELETE .../approval?version=N` takes it back. | 200 |
| `GET /campaigns/{id}/launch` | The launch check, and what the status can be changed to | 200 |
| `POST /campaigns/{id}/status` | Set the campaign to `active`, `completed` or back to `planned` | 200 |
| `GET /campaigns/{id}/activity` | What happened, newest first. `next` in the answer is the `before` of the next page. | 200 |
| `GET /campaigns/{id}/brand-check` | Every rule of the brand and whether the newest texts keep it, with the places. Calls no model. | 200 |
| `POST /campaigns/{id}/brand-check` | Let a model judge the voice and the guidelines. Usually one call, and a second one if the first answer cannot be read; read the result with `GET`. | 202 |
| `GET /brands`, `POST /brands` | Your brand profiles, and a new one | 200, 201 |
| `GET`, `PUT`, `DELETE /brands/{id}` | Read, change or delete one. A change needs `base`, the `version` you read. | 200, 200, 204 |
| `POST /brands/drafts`, `GET /brands/drafts/{id}` | A profile suggested from a public page. Usually one call, and a second one if the first answer cannot be read. Nothing is saved as a brand. | 202, 200 |
| `GET /audiences`, `POST /audiences` | Your saved audiences, and a new one | 200, 201 |
| `GET`, `PUT`, `DELETE /audiences/{id}` | Read, change or delete one. A change needs `revision`. | 200, 200, 204 |
| `GET /campaigns/{id}/audience-draft` | An audience from the brief and the personas of the last run. Not saved. | 200 |
| `GET /campaigns/{id}/results` | Saved numbers by channel, day and text, with targets and test sizes, what `limits` them, and which may count twice (`overlaps`) | 200 |
| `POST /campaigns/{id}/results/preview` | Read a CSV file and say what was understood. Saves nothing. | 200 |
| `POST /campaigns/{id}/results/imports?name=week.csv` | Save the rows of the file | 201 |
| `DELETE /campaigns/{id}/results/imports/{import}` | Delete an import with its rows | 200 |
| `GET /results/sources` | The services that this server can ask for results, and what each of them `counts`. Empty: none is [set up](RESULTS.md) | 200 |
| `POST /campaigns/{id}/results/sources/{source}/preview` | Ask one (`ga4`, `buffer` or `brevo`), and say what it knows. Saves nothing. | 200 |
| `POST /campaigns/{id}/results/sources/{source}/imports` | Save what the preview with this `fingerprint` said | 201 |
| `PUT`, `DELETE /campaigns/{id}/results/targets/{metric}` | Set or remove a target, such as `{"value": 500}` | 200 |
| `GET /campaigns/{id}/results/compare?first=ads-1-v1&second=ads-2-v1` | Two texts by `rate=click`, `conversion` or `key_event` | 200 |
| `PUT /campaigns/{id}/landing-page` | The page that the links lead to: `{"url": "https://..."}` | 200 |
| `GET /campaigns/{id}/links` | The tagged link of every ad, post and email | 200 |
| `GET /campaigns/{id}/calendar` | The posts and emails by day | 200 |
| `GET /campaigns/{id}/exports/{file}` | `ads.csv`, `social-calendar.csv`, `emails.zip` or `calendar.ics` | 200 |
| `GET /campaigns/{id}/content/{item}/refine` | What can be asked for in this text: its `parts`, the model calls, and in `offers` what waits for your decision | 200 |
| `POST .../refine` | Change the text, or one `part` of it, as `instruction` says. Needs `base_version`. | 202 |
| `POST .../options` | Write 2 to 5 options for one `part`. Needs `base_version`. | 202 |
| `POST .../options/{id}/pick`, `/dismiss` | Put an option into the text as a new version (needs `base_version`), or drop them all | 201, 204 |
| `GET /campaigns/{id}/assistant` | The conversation with the assistant, with the proposals in each answer | 200 |
| `POST .../assistant/messages` | Ask about the campaign, or for a change of it: `question`, and in `about` the id of the text that is open | 202 |
| `POST .../assistant/retry`, `/stop` | Ask the last question again if it has no answer, or wait no longer | 202, 200 |
| `POST .../assistant/proposals/{id}/apply`, `/dismiss` | Carry out a proposal (needs `revision`), or note that you do not want it | 200, 204 |
| `DELETE /campaigns/{id}/assistant` | Delete the conversation. What was applied stays. | 204 |
| `POST /campaigns/{id}/content/{item}/deliveries` | Send an approved `version` to the [webhook](WEBHOOK.md) of the server | 202 |
| `GET /webhook` | Where approved texts go, and whether it works | 200 |
| `GET /webhook/deliveries` | What was sent and what waits, newest first. `next_before` is `before` for the next page. | 200 |
| `POST /webhook/deliveries/{id}/repeat` | Send one again | 202 |
| `GET /connectors` | Whether [Buffer and Brevo](CONNECTORS.md) are connected, and what is wrong with a key | 200 |
| `GET /campaigns/{id}/content/{item}/parts/{n}/buffer?version=1` | What would go to Buffer for the `n`th post, and the channels it can go to | 200 |
| `POST /campaigns/{id}/content/{item}/parts/{n}/buffer` | Send it: `version` and `channel_id`, and `due_at` to schedule it | 202 |
| `GET /campaigns/{id}/content/{item}/parts/{n}/brevo?version=1` | What would go to Brevo for the `n`th email, and the senders it can come from | 200 |
| `POST /campaigns/{id}/content/{item}/parts/{n}/brevo` | Send it as a draft: `version` and `sender_id` | 202 |
| `GET /campaigns/{id}/deliveries` | The last delivery of every post and email, for each version, channel and sender | 200 |
| `GET /deliveries` | What was sent to the webhook, Buffer and Brevo, newest first. Pages as in `GET /webhook/deliveries`. | 200 |

- **Nothing is overwritten.** A change names the `revision` or the `base_version` it started from. If there is a newer one, the answer is 409 `conflict`; read it and decide again. In a team, the message of a save that is refused names the member who was first: for a campaign, a text, a fact, a source, an audience and a brand ([ADR-077](DECISIONS.md)). A key and the user of the computer have no name.
- **A run repeats only what no longer holds.** The plan names each step that is `taken_over`, with the run it comes from, and `expected_calls` counts only the steps that run. A text that is edited is read by later steps as edited, so the texts made from it are written again. If nothing has changed, the plan is `up_to_date` and `generate` answers 409 ([ADR-051](DECISIONS.md)).
- **Not every channel gets a text.** Posts are for social networks, ads for places that sell them, and the type of the campaign decides if there are emails. `channel_note` of the plan says in words which channels of the brief no text is for, and which texts are for no single channel. It is empty if there is nothing to say.
- **A plan with a budget** has two numbers for each channel: `share_percent` is the share of the work, from `weight`, and `budget_amount` is money, from `budget_weight`.
- **Send `expected_calls` of the plan you approve.** An edit or another model can change the plan without a new `revision`. If the number is different now, the answer is 409 and nothing starts.
- **Generating again adds versions.** Edits stay in the list of versions. A text has `"outdated": true` if something that it depends on has changed since: a field of the brief, the brand, or the sources. `outdated_by` says which of the three. It ends when someone approves the text for what the campaign says now. A text that is not outdated is not written again, unless a text it was made from was edited.
- **Sources** ([ADR-071](DECISIONS.md)) are up to 10 texts of 20,000 characters; a longer one gets 422, and nothing is cut when it is saved. One that is too long only because `[REDACTED]` took the place of a key in it gets 400. A text that the campaign has already from the same place, which is the same address, or the same title where there is no address, gets 409 `conflict` with the title of the source that has it: the research would list the two as one. All of them together get `read_limit` bytes of a request in UTF-8, in which a character of English has one byte and one of Japanese three. A title with its date counts, and so does what is read of an address: its first `read_url_limit` characters, or nothing if that is 0. `read_characters` of a source says how many of its `characters` that leaves, from the start. A change of a source raises the revision of the campaign: every answer has it as `campaign_revision`, for your next `PATCH` or `generate`. `url` is a note, and the server does not open it; one that is no `http` or `https` address gets 422 `invalid_address`.
- **An edit is checked** against the contract of the text, like an edit at an approval. A refused one gets 422 `invalid_edit`, with the field in every problem: `emails.0.subject: String should have at most 150 characters`.
- **The brief has six optional fields**: `objective`, `budget` (`{"amount": 5000, "currency": "EUR"}`), `duration_weeks`, `key_messages`, `exclusions` and `language` (a tag such as `it`). `GET /brief-options` lists what they can be, and `brief_options` of a campaign type which of them it uses. `duration_problem` of a campaign says when `duration_weeks` and `dates` differ by a week or more; nothing is changed or refused.
- **What was not checked is said.** `notes` of a text are advice from code. `word_rules` says whether rules for risky claims exist in its language; if its `message` is not empty, no note does not mean no problem. `key_messages` has the fields that hold each key message word for word. The check of a draft answers with `notes` and `key_messages` too.
- **`limits` says beforehand what fits.** `fields` has a rule for every field that can be written: `emails[].subject` stands for the subject of every email. `cases` has the lengths that depend on another field. The first case whose `field` equals one of `equals`, or has one of `contains` in it, counts; upper and lower case are the same.
- **A change on request** ([ADR-061](DECISIONS.md)) is a run of the campaign with `run.change` set. Poll, resume and cancel it like any other. A part is a place in `data`, such as `emails.1` or `emails.1.subject`; everything outside of it stays word for word. If the text gets a newer version while the run writes, the result is not added: it waits in `offers`. `language` of an offer is the language of its options, if the brief named one.
- **The assistant** ([ADR-062](DECISIONS.md)) changes nothing itself. Its answer is plain text with typed `proposals`: `change_brief`, `change_fact`, `refine_text` and `generate_text`. `change_fact` changes the fact sheet and no text. A changed field of the brief has its values as in the brief (`old`, `new`) and in words (`old_text`, `new_text`); an empty one is `null` and `""`. `apply` checks one again before it carries it out: 409 `conflict` if what it is about has changed. `outdated` says so in advance. Poll the conversation while the `state` of its last message is `working`; `failed` comes with `error`, and with `retry_after` in seconds if the provider named a time. `unknown_numbers` are the numbers in the answer that the campaign does not have. Questions count as run starts.
- **Buffer and Brevo** ([ADR-070](DECISIONS.md)). A part counts from 1. `only_draft` of a channel says why a post cannot be scheduled there, and `due_at` has to be on the day of the post. A delivery is `waiting`, `delivered`, `failed` or `unknown`. `unknown` means that it may be there: nothing is repeated, and a person has to look. If this version is there already, or may be, a request without `after` gets 409, and its message names the member of the team who sent it, if one did; with the id of that delivery as `after` it makes a second one.
- **A suggested type** ([ADR-072](DECISIONS.md)) is advice. Poll it until `running` is false. `workflow` is a type and `leave_out` the optional steps that the brief does not need; to use them, send them as `workflow` and `skip_steps` of a campaign. `reason` is in the words of the model, as one line of plain text without control characters. If the model gave no usable answer, `workflow` is null and `problem` says why. The offline demo does not read a brief, so it never suggests a type and answers with `simulated`.
- **An incomplete brief** has no plan and gets no suggested type: 422 `incomplete_brief`, with the missing fields in `details`. A campaign whose brand was deleted has none either: 409 until you send another `brand_id` or `null`.
- **Notes are advice.** `notes` of a text lists what code found, each with its field and its words. `source` says which check it was: `claim`, `exclusion`, `language`, `figure`, `old_value`, `property`, `placeholder`, `brand` or `repeat` (an item that says the same as an earlier one, such as two emails with one body). If `can_accept` is true, a person can mark the words as right.
- **An approval belongs to a version.** `review` of a text is about its newest version, so it is `draft` again after every edit. It is empty for texts that nobody publishes, such as the plan.
- **Going live** needs `check`, the `digest` of the launch check that you read. If the check says something else by now, the answer is 409. With open points it also needs a `reason`, or the answer is 422 `invalid_edit`. The log keeps it.
- **A brand is a link, an audience is a copy.** A changed brand counts at once for every campaign with its `brand_id`. For an audience, you put its `brief_text` into the brief and send `audience` with its `id` and `revision`; later changes of the audience do not reach the campaign.
- A page of `GET /campaigns` begins with the campaigns that changed since the page before and that would otherwise be missed. So it can have more than `limit`, and a campaign can come twice: the later one is right. A cursor works only with the `sort` it was made for.
- **The strategy has no store of its own.** It is read from the record of the run. `made_by` of a part is the run that found it out, which is an earlier one if `taken_over` is true. `lost` counts later runs whose record was deleted or cannot be read, and `run.outdated_by` names what has changed since that the research depends on: the brief, or the sources.
- **Follow a run** with `GET /campaigns/{id}/run`, every 2 seconds while `running` is true. When `texts` has grown or the run has stopped, read the campaign again. Every answer is the whole state ([ADR-052](DECISIONS.md)).

### Results

Send the file itself as the body, with `Content-Type: text/csv`:

```bash
curl -X POST "http://localhost:8000/api/v2/campaigns/$ID/results/preview" \
  -H "X-API-Key: $KEY" -H "Content-Type: text/csv" --data-binary @week.csv
```

```csv
Day,Channel,utm_content,Impressions,Clicks,Conversions,Spend,Revenue
2026-12-29,Facebook,ads-1-v1,1200,31,2,14.50,58.00
```

- **Columns.** A day, a channel and at least one measure are needed. Other usual headings are read too, such as `Date`, `Platform` or `Cost`. The preview says which column was read as what, and names each row that is left out with the reason.
- **Empty means not measured.** A measure is `null` when a file does not have it, when one of the added rows does not have it, or when it would be a division by zero. Write 0 in the file where there was none.
- **Dates.** `2026-12-29` is always clear. If every date of a file can be read in two ways, the answer is 422 `ambiguous_dates` with an example in `details`. Send it again with `day_first=true` or `false`.
- **The same rows** a second time are refused with 409, as long as all of them count. If two files have the same day and channel, the newer one counts, and deleting it brings the older rows back. A file that comes again after a newer one took some of its days is saved: it is the newest then, and its older copy is deleted.
- **A file and a service** never replace each other. `overlaps` names each channel or text for which both have impressions or clicks. If they are about the same posts, those count twice ([what to do](RESULTS.md#two-sources-for-one-channel)).
- **Targets** for `spend`, `cpc` and `cpa` are ceilings, all others are goals to reach. `ctr` and `cvr` are shares: 0.025 is 2.5%.
- **A number that is not complete.** If some rows have no spend, `measured` is `null`, `known` is what the other rows add up to, and `missing` names the channels without it. `known` is a lower limit and not the total. If it is over a ceiling already, the state is `not_met`; if it reaches a goal already, `met`; otherwise `no_data`. The same holds for impressions, clicks, conversions and revenue, but not for rates and costs per click or conversion. It also holds for `visits` and `key_events` while one of the `limits` other than `sampled` stands: then `missing` is empty, because it is the service that may have more.
- **`channels` of a day** says how many channels have a row for it. A day with fewer channels than others can have lower numbers for that reason alone.
- **A comparison** is `not_enough` until both texts have the `needed` impressions (for `click`), clicks (for `conversion`) or visits (for `key_event`). Its reasons are in [ADR-056](DECISIONS.md).

Results of a service take the same two steps ([ADR-074](DECISIONS.md)): `preview`, and then `imports` with the same body and the `fingerprint` of the preview. `GET /results/sources` says what a service `counts`. One that counts `visits`, such as Google Analytics, is asked for a period:

```bash
curl -X POST "http://localhost:8000/api/v2/campaigns/$ID/results/sources/ga4/preview" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"first_day": "2026-12-01", "last_day": "2026-12-29"}'
```

- **`visits` and `key_events`** come from the website, and all other measures from the channels. They stand next to each other and are never added up. `key_events_per_visit` can be above 1.
- **`left_out`** counts the visits that belong to no text of the campaign, with the `reason`. **`limits`** says what makes the numbers less sure: `sampled` (with the `share` that was read), `withheld`, `other_row`, `cut` and `unfinished` (with a `day`). A `share` or a `day` that the service did not say is `null`.
- **`link_names`** are the values of `utm_campaign` to look for. A name is taken in the form that links have, so `Spring Launch!` is `spring-launch`; one without a letter or a digit gets 422. Without `link_names` it is the name of the campaign now, and the names of the last import from this service.
- **Whose visits.** `namesakes` are your other campaigns with such a name in their links: they have it now, or an import of theirs was asked for with it. `shared` is true if others than you and your team can use the server: all of them read the same property, so links of somebody else with the same name count too. In both cases the visits cannot be told apart.
- **The newest answer that covers a day** counts for the whole day. Earlier imports whose days are all covered are deleted when it is saved; `replaced` in the preview is the number of their rows.
- **The same answer** is one with the same visits, `limits` and `link_names`, if no newer one is about its days.

One that counts `totals`, which is Buffer or Brevo, gives the total of each post or email that the campaign sent there ([ADR-075](DECISIONS.md)). It needs no question:

```bash
curl -X POST "http://localhost:8000/api/v2/campaigns/$ID/results/sources/buffer/preview" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d '{}'
```

- **`counted`** has a row for each one with a number: the `tag` of its text, the `channel` it went to, the `day` it went out in UTC, `impressions` and `clicks`. What the service does not report is `null`.
- **`left_out`** has all others with the `reason` ([what each one means](RESULTS.md#what-is-left-out)). None of them is a 0. `stays` is true if a number of this text in this channel was saved before. `more` is the number of older ones that the service was not asked about.
- **What saving would change.** `replaced` counts the rows of earlier answers that go, and `dropped` names those whose post has no newer number. `incomplete` has the totals of the campaign that become `null`, because the service does not report them. `file_channels` are the channels of your files, which can have the same posts under another name.
- **The newest total** of a text in a channel counts, whatever its day. A post that a newer answer does not have keeps its last one.
- **The same answer** is one with the same rows, if all of them count.

For every service:

- **400** `bad_request`: Buffer or Brevo was asked for days, or Google Analytics without them; the settings of the service cannot be used; or the answer to save has no number.
- **409** when saving: the service says something else by now, or the same answer is saved already.
- **429** `rate_limited`: the [limit](#limits) of the key or the team, or of the whole server, is reached, and nothing more was asked.
- **502** `source_failed`: the service gave no answer, or only a part of one.

Nothing was saved in any of these cases.

### Links, calendar and files

- **`utm_content`** names the text and its version: `ads-2-v3` is the second ad in version 3. In an import, the same column connects a row with its text.
- **The CSV files** are UTF-8 with commas. A cell that a spreadsheet would run as a formula begins with `'`; take one away to get the text. A formula inside a cell, after a semicolon, a tab or a line break, has a `'` of its own.
- **`emails.zip`** has an HTML and a text file for each email, and `emails.json` with subjects, days and links. The HTML names the language of the text if the brief does.
- **`calendar.ics`** needs the first day of the campaign (`dates.start`). Without it the answer is 409.
- Every file says who wrote the text: AI with the name of the model, or AI and a person who edited it. It also says whether the version is approved ([ADR-057](DECISIONS.md)).

### Runs

Every run of yours, also those of `/api/v1`, and for the local user those of the command line. The paths are below `/api/v2`.

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /runs` | Your runs, newest first, with their campaign. `status` filters, `next` is the `cursor` of the next page. `unreadable` names stored runs that cannot be read. | 200 |
| `GET /runs/{id}` | The steps with time, models, calls, tokens, retries and errors, and what the run can do next | 200 |
| `GET /runs/{id}/steps/{step}` | The result of a step as `data` and as HTML, its claims with their sources, its review and each model call | 200 |
| `POST /runs/{id}/steps/{step}/approve` | Approve a waiting step. `data` is the whole result with your changes, as in [Approving a step](#approving-a-step). | 202 |
| `POST /runs/{id}/steps/{step}/reject` | Reject a waiting step, which cancels the run | 200 |
| `POST /runs/{id}/pause` | Stop after the steps that are running. The run can be resumed. | 202 |
| `POST /runs/{id}/resume`, `/cancel` | Continue a run, or end it for good | 202, 200 |
| `DELETE /runs/{id}` | Delete the record of a run for good, with its results and its numbers. Only for a run that belongs to no campaign, and not while it executes (409): `can_delete` says whether it can. The record of a campaign's run goes when the campaign is deleted. | 204 |

- **`interrupted`** means that the record says "running", but the program that executed the run has stopped. The run can be resumed. Only a Python program that calls `WorkflowEngine` itself does not say that it works on a run.
- **`elsewhere`** means that another program on the same data executes the run: a second server or the command line. Only there can it be stopped ([ADR-052](DECISIONS.md), [ADR-082](DECISIONS.md)).
- **A step with `taken_from`** was done by that earlier run, so it has no attempts, no time and no calls of its own ([ADR-051](DECISIONS.md)).
- **`limits`** of a step that waits says what an edit may write, as for a text of a campaign.
- A run without a step left to start ignores a pause and ends as usual. One that waits for an approval by then keeps waiting.
- The numbers of a step come from the events in the record, which keeps the last 500. `events_cut` says when early ones are missing.

### What you changed

Counted by code from the versions that are stored. No model is called ([ADR-067](DECISIONS.md)).

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /learning` | `writing`: how much of the texts of each agent and prompt version you kept. `critic`: for each kind of text, how often the critic's verdict was yours. | 200 |
| `GET /brands/{brand}/suggestions` | Words that you keep removing from the texts of a brand, each with the texts where you did | 200 |
| `POST /brands/{brand}/suggestions` | Decide about a suggested `term`: `accept` adds it to the banned terms, `reject` does not. It is not suggested again. | 200 |

- **Only approved texts count**, and the 200 newest. `written_again` counts the texts that were written again for the same input and never approved.
- **`share` and `often` are empty** with fewer than `needed` texts. The counts are always there.
- **A `term` that is not suggested any more** gets 409. If the brand has no room for another banned term, the answer is 422 `invalid_edit`.
- **`accept` changes the brand**, so the texts of its campaigns are `outdated` then, also approved ones, until you generate or approve them again.

### Settings

`GET /api/v2/settings` says how the server is set: provider, fallbacks and models, which keys are set (never a part of one), the limits, and what the provider in use and its fallbacks may do with your data. The folders of the data are in it for the local user only. Nothing can be changed here: edit `.env` and start the server again.

### Browser sessions

`POST /api/v2/session` with an `X-API-Key` answers with a cookie that is valid for 7 days, `GET` says who is signed in, and `DELETE` ends the session. The cookie is `HttpOnly` and `SameSite=Strict`, and works only below `/api/v2`. Every request that uses it to change something also needs the header `X-CF-Client` (any value). A session ends early when its key is taken out of `CF_API_KEYS`. Programs should send a key instead.

`GET /api/v2/sessions` lists your open sessions with their start and end, and `DELETE /api/v2/sessions` ends all of them.

`campaign-forge serve` runs the API and the campaign app for you alone, on 127.0.0.1 and without a key. It prints a link that signs in one browser.

### Members of a team

Several people can work on the campaigns of one key or of one computer, each with a password and a role ([ADR-073](DECISIONS.md), [how to start](DEPLOYMENT.md#a-team)). A program goes on with its key.

| Method and path, below `/api/v2` | What it does | Success |
| --- | --- | --- |
| `GET /sign-in` | Whether anybody can sign in here with a password, and how many characters a new one needs. Needs no sign-in, like the next three. | 200 |
| `POST /sign-in` | Open a session with `email` and `password` | 200 |
| `POST /sign-in/link` | Whom a link is for, by its `token`: what stands behind `#token=`. Does not use the link. | 200 |
| `POST /sign-in/link/password` | Choose a `password` with the `token` of a link, and sign in. The link works once. | 200 |
| `PUT /session/password` | Change your own password: `current` and `new`. Your other sessions end. | 200 |
| `GET /members` | Everybody in the team, with role and state | 200 |
| `POST /members` | Invite somebody: `name`, `email` and `role`. The answer has the `token` of the link, once. | 201 |
| `PATCH /members/{id}`, `DELETE /members/{id}` | Change the `role`, or remove a member. 409 for the last owner who can sign in. | 200, 204 |
| `POST /members/{id}/link` | A new link, for a forgotten password or an invitation that has expired. The one before ends. | 200 |

- **Roles** are `viewer`, `editor`, `approver` and `owner`, and each can do what the one before it can. The session lists what its user may do in `permissions`:

  | Permission | For | From |
  | --- | --- | --- |
  | `read` | Every other `GET`, and one's own sessions and password | `viewer` |
  | `edit` | Every other `POST`, `PUT`, `PATCH` and `DELETE` | `editor` |
  | `approve` | `POST` and `DELETE .../approval`, `POST .../status`, and the decision about a step that waits, also in `/api/v1` | `approver` |
  | `send` | `POST .../deliveries`, `.../repeat`, `.../parts/{n}/buffer` and `.../parts/{n}/brevo` | `approver` |
  | `delete` | `DELETE /campaigns/{id}` and `DELETE /runs/{id}` | `owner` |
  | `members` | `/members` | `owner` |

- **An API key** has all of them except `members`.
- **403 `forbidden`** says who can do it instead. A new role counts from the next request on.
- **Who it was** is in `person` of an entry of the history, `approved_by` of a review, `saved_by` of a version, `asked_by` of a question to the assistant and `sent_by` of a delivery. It is the name at that time, and `null` for a key, for the user of the computer and for what the program does by itself. The decision about a step that waited has the name in its `detail`, or in its `error` if it was rejected.

## Authentication and tenancy

- **API keys.** Keys come from `CF_API_KEYS`, and comparisons run in constant time. With no keys configured, every endpoint below `/api/` answers 401, so the API is closed by default. The server does not start with a key under 8 characters, and warns about one under 16.
- **Before the body.** The key is checked before the body is read or parsed. A wrong key answers 401, whatever the body holds.
- **Behind a proxy.** The limits on wrong keys and on signing in count by client address, and an IPv6 address by its /64 network. Set `FORWARDED_ALLOW_IPS` to the address of your proxy, or all clients count as one ([DEPLOYMENT.md](DEPLOYMENT.md#behind-a-proxy)).
- **Headers.** Every answer of the API, errors too, forbids caching (`no-store`), frames and use by other sites. Only the files of the campaign app may be cached. With `CF_API_HSTS_SECONDS`, answers to requests over HTTPS have `Strict-Transport-Security`. There is no CORS: a browser app on another address cannot use the API.
- **Tenancy.** Each key is its own tenant scope: a key never sees another key's runs, custom workflows or memory. The scope id is derived from a hash of the key, so the key itself is never stored. The [members of a team](#members-of-a-team) share one scope.

## Limits

| Limit | Setting | Default | When exceeded |
| --- | --- | --- | --- |
| Requests per minute, per key | `CF_API_RATE_LIMIT` | 120 | 429 with `Retry-After` |
| Requests per minute of the web app, per user or member | five times `CF_API_RATE_LIMIT` | 600 | 429 with `Retry-After` |
| Wrong API keys per minute, per client address | (fixed) | 10 | 429 with `Retry-After`, also for the right key |
| Attempts to sign in for one email address, in 15 minutes | (fixed) | 10 | 429 with `Retry-After`, also for the right password |
| Attempts to sign in, and uses of a link, per minute and client address | (fixed) | 20 | 429 with `Retry-After` |
| Passwords that are compared at once | (fixed) | 2, and 8 that wait | 503 with `Retry-After` |
| Members of a team | (fixed) | 50 | 503 |
| Size of a request body, in bytes | `CF_API_MAX_BODY_BYTES` | 2,000,000 | 413 |
| Starts of work for a model per minute, per key: a run, resuming or approving one, a change on request, options, a question to the assistant or its proposal, a brand check, a brand draft, a suggested type | `CF_API_RUN_LIMIT` | 10 | 429 with `Retry-After` |
| Questions to Google Analytics per hour, per key and for the whole server | (fixed) | 30 and 100 | 429 with `Retry-After` |
| Requests to Buffer for results: per key in an hour, per key in 24 hours where several keys share the server, and for the whole server in 24 hours | (fixed) | 10, 15 and 30 | 429 with `Retry-After` |
| Requests to Brevo for results per hour, per key and for the whole server | (fixed) | 30 and 60 | 429 with `Retry-After` |
| Posts of Buffer, and emails of Brevo, in one answer | (fixed) | 60 and 20 | It is about the newest ones, and `more` counts the others |
| Background runs executing at once, per process | `CF_API_MAX_ACTIVE_RUNS` | 4, and as many answers of the assistant | 503 with `Retry-After: 30` |
| Campaigns, and saved audiences, per key | (fixed) | 1,000 and 200 | 503 |
| Versions of one text | (fixed) | 500 | 503 |
| Facts, and words marked as right, per campaign | (fixed) | 200 and 1,000 | 503 |
| Deliveries that wait, per key: to the webhook, and to Buffer and Brevo | (fixed) | 1,000 each | 503 |
| Custom workflows per key | (fixed) | 50 | 503 |
| Imports per campaign | (fixed) | 50 | 503 |
| Rows in one import | (fixed) | 20,000, with the rows that cannot be read | 422 |
| Different channels in one import | (fixed) | 1,000 | 422 |

A team counts as one key, together with the key of the same campaigns. Only the requests of the web app are counted for each member.

Limits live in process memory. They reset on restart and apply per process; the API is designed for a single node (ADR-009).

## Errors

Every error has the same shape:

```json
{"error": {"type": "not_found", "message": "Run 'run-x' not found.", "details": [], "request_id": "5f0c..."}}
```

| Status | `type` | Typical cause |
| --- | --- | --- |
| 400 | `bad_request` | A step that cannot be skipped, an input the workflow does not take, a built-in workflow id reused |
| 401 | `unauthorized` | Missing or invalid `X-API-Key`, no keys configured, or a session that has ended |
| 403 | `missing_header` | A change with a session cookie, or a sign-in, but without `X-CF-Client` |
| 403 | `forbidden` | The [role](#members-of-a-team) of the member does not allow it |
| 403 | `wrong_password` | The address and the password do not belong together, or the current password is wrong |
| 403 | `provider_not_allowed` | `FREE_ONLY` refused the configured provider |
| 404 | `not_found` | Unknown agent, workflow or run, including one owned by another key |
| 409 | `conflict` | An illegal state change, such as cancelling or resuming a completed run, resuming one that is still executing, or approving a step that is not waiting for approval. The run stays as it is. In `/api/v2`, also a change that started from an older revision or version |
| 413 | `too_large` | The body is over the limit |
| 422 | `invalid_edit` | Edited data that breaks the contract of the deliverable (`details` lists every problem). A waiting run keeps waiting. Also a fact whose value cannot be read as its kind, or a missing `reason` |
| 422 | `incomplete_brief` | The brief of a campaign has gaps (`details` names the fields) |
| 422 | `unreadable_file` | An imported file that cannot be understood as a whole. The message says why |
| 422 | `ambiguous_dates` | Dates that can be read in two ways (`details` has an example) |
| 422 | `weak_password` | A new password that is too short or repeats a few characters. The message says what to change |
| 422 | `invalid_address` | A landing page that is not an address people can open |
| 422 | `invalid_request`, `invalid_workflow` | A malformed body, or a workflow definition that fails validation (`details` lists every problem). Resuming a run or approving a step checks the run's stored definition too; rejecting a step does not |
| 429 | `rate_limited` | A limit of the key, the team or the whole server was hit, or the client sent too many wrong keys |
| 502 | `service_error` | Buffer or Brevo refused a request or did not answer. The message says what to do |
| 502 | `source_failed` | A service that was asked for results gave none. The message says why |
| 503 | `at_capacity` | Too many runs executing at once, or one of the [limits](#limits) on what can be stored |
| 4xx | `http_error` | What the web framework refuses itself, such as a method that an address does not have (405) or a body that cannot be read as JSON (400) |
| 500 | `unreadable_run` | The run is stored, but its record is damaged or was written by a newer version |
| 500 | `storage_error` | The campaign database is locked, full or damaged |
| 500 | `internal_error` | An unexpected error; no internals are returned |

Error messages are passed through the secret redactor before they leave the server.

Every answer has an `X-Request-ID` header; an error has the same id in its body. The log lines of the request and of a run that it starts carry it too, so with the id you find what happened. The server makes the id and ignores one that a client sends.

## Notes

- **Custom workflows** are stored in the memory database, with the campaigns. `POST /api/v1/workflows` with an id that you have already used replaces that workflow, and `DELETE /api/v1/workflows/{id}` deletes it. They are checked again when they are read. One that is not valid any more, for example because a plugin is gone, is not in the list; the header `X-Invalid-Workflows` has its id, and `GET /api/v1/workflows/{id}` answers 422 with the problems ([ADR-053](DECISIONS.md)).
- **Two servers on the same data.** Only the process that started a run can cancel it. The others show it as running, and refuse to resume or cancel it (409).
- **Background runs.** A run executes in a thread inside the API process. If the process restarts mid-run, the run keeps its last checkpoint and can be resumed with `POST /api/v1/executions/{id}/resume`, or `POST /api/v2/campaigns/{id}/resume` for a campaign.
- **Example client:** [`examples/api_client.py`](../examples/api_client.py).
