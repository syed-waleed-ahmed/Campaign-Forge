# HTTP API

The FastAPI service runs the same workflows as the command line. `/api/v1` starts and reads single runs.
`/api/v2` is for campaigns that people keep working on; the campaign app uses nothing else. A run
executes in the background: you start it, and then poll it.

The full schema is in [openapi.json](openapi.json) and describes every field. A running server also has
it at `/openapi.json`, and as interactive documentation at `/docs`. This page has the endpoints, the
rules that a client must know, the limits and the errors.

- [Run the service](#run-the-service)
- [Authentication](#authentication)
- [Single runs](#single-runs)
- [Campaigns](#campaigns)
- [Texts and versions](#texts-and-versions)
- [Facts, sources and the launch check](#facts-sources-and-the-launch-check)
- [Brands and audiences](#brands-and-audiences)
- [Changes on request and the assistant](#changes-on-request-and-the-assistant)
- [Results](#results)
- [Links, calendar and files](#links-calendar-and-files)
- [Deliveries](#deliveries)
- [Runs](#runs)
- [Learning and settings](#learning-and-settings)
- [Limits](#limits)
- [Errors](#errors)
- [Notes](#notes)

## Run the service

```bash
pip install -e ".[api]"
export CF_API_KEYS=dev-key-0123456789          # comma-separated; each key has data of its own
export CF_PROVIDER=fake                        # optional: the offline demo, without a provider key
python -m campaign_forge.api --port 8000       # or: uvicorn campaign_forge.api.app:create_app --factory
```

To check a running server:

```bash
python scripts/api_smoke.py http://127.0.0.1:8000 dev-key-0123456789
```

Docker, a proxy with HTTPS and a team are in [DEPLOYMENT.md](DEPLOYMENT.md), and every setting is in
[CONFIGURATION.md](CONFIGURATION.md). `campaign-forge serve` runs the API and the campaign app for one
person, on 127.0.0.1 and without a key. It prints a link that signs in one browser.

## Authentication

| Who | How | Where |
| --- | --- | --- |
| A program | The header `X-API-Key` | `/api/v1` and `/api/v2` |
| A browser | The cookie of a session, and the header `X-CF-Client` (any value) for every change | `/api/v2` |

- **Keys** come from `CF_API_KEYS`. Without one, every endpoint below `/api/` answers 401. The server
  does not start with a key of less than 8 characters, and warns about one of less than 16. The key is
  checked before the body is read.
- **Each key sees only its own data.** What belongs to another key answers 404.
- **A session** is valid for 7 days. It ends early when its key is taken out of `CF_API_KEYS`. The cookie
  is `HttpOnly` and `SameSite=Strict`.
- **There is no CORS.** A browser app on another address cannot use the API.
- **Open without a sign-in** are `/health`, `/openapi.json`, `/docs`, the files of the campaign app, and
  the paths `/sign-in`, `/sign-in/link` and `/sign-in/link/password`.

Paths below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `POST /session` | Open a browser session for the key in `X-API-Key` | 200 |
| `GET /session` | Who is signed in, and what they may do (`permissions`) | 200 |
| `DELETE /session` | End this session | 204 |
| `GET /sessions` | The open sessions of this user, with start and end | 200 |
| `DELETE /sessions` | End all of them | 204 |
| `GET /sign-in` | Whether anybody can sign in with a password here, and the length that a new one needs | 200 |
| `POST /sign-in` | Open a session with `email` and `password` | 200 |
| `POST /sign-in/link` | Whom a link is for, by the `token` behind `#token=`. Does not use the link. | 200 |
| `POST /sign-in/link/password` | Choose a `password` with the `token`, and sign in. A link works once. | 200 |
| `PUT /session/password` | Change your own password: `current` and `new`. Your other sessions end. | 200 |

### Members and roles

Several people can work on the campaigns of one key or of one computer, each with a password and a role
([ADR-073](decisions/0073-team-workspace-and-roles.md)). A program goes on with its key. Paths below
`/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /members` | Everybody in the team, with role and state | 200 |
| `POST /members` | Invite somebody: `name`, `email`, `role`. Only this answer has the `token` of the link. | 201 |
| `PATCH /members/{member_id}` | Change the `role`. 409 for the last owner who can sign in. | 200 |
| `DELETE /members/{member_id}` | Remove a member. 409 for the last owner who can sign in. | 204 |
| `POST /members/{member_id}/link` | A new link, for a forgotten password or an expired invitation. The one before ends. | 200 |

Each role can do what the one before it can. A new role counts from the next request.

| Permission | For | From |
| --- | --- | --- |
| `read` | Every `GET` except `/members`, and one's own sessions and password | `viewer` |
| `edit` | Every other `POST`, `PUT`, `PATCH` and `DELETE` | `editor` |
| `approve` | `POST` and `DELETE .../approval`, `POST .../status`, and the decision about a step that waits | `approver` |
| `send` | `POST .../deliveries`, `.../repeat`, `.../buffer` and `.../brevo` | `approver` |
| `delete` | `DELETE` of a campaign or of the record of a run | `owner` |
| `members` | `/members` | `owner` |

An API key has all of them except `members`. 403 `forbidden` says who can do it instead. Entries of the
history, approvals, versions, questions and deliveries have the name of the member who made them. The
name is `null` for a key, for the user of the computer and for what the program does by itself.

## Single runs

These paths are complete:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /health` | Whether the server is alive | 200 |
| `GET /api/v1/agents` | Every agent: inputs, output kind, model class | 200 |
| `GET /api/v1/agents/{agent_id}` | One agent, with its rubric and limits | 200 |
| `GET /api/v1/workflows` | The built-in templates and your own workflows | 200 |
| `POST /api/v1/workflows` | Store a workflow, after it was validated. One of yours with the same id is replaced. | 201 |
| `GET /api/v1/workflows/{workflow_id}` | A definition as JSON | 200 |
| `DELETE /api/v1/workflows/{workflow_id}` | Delete a workflow of yours. Its runs stay. | 204 |
| `POST /api/v1/workflows/{workflow_id}/run` | Start any workflow that you can see | 202 |
| `POST /api/v1/campaigns` | Start a built-in `workflow`, by default `full-campaign` | 202 |
| `GET /api/v1/campaigns/{campaign_id}` | That run, with its brief and its report as Markdown | 200 |
| `GET /api/v1/executions` | Your runs, newest first. `limit` (1 to 500) and `offset` give pages. | 200 |
| `GET /api/v1/executions/{execution_id}` | Status, steps, usage, and outputs with claims and evidence | 200 |
| `POST /api/v1/executions/{execution_id}/resume` | Continue a paused, failed or interrupted run | 202 |
| `POST /api/v1/executions/{execution_id}/cancel` | Cancel a run | 200 |
| `POST /api/v1/executions/{execution_id}/approve` | Approve, edit or reject a step that waits | 202 |
| `GET /api/v1/providers` | The providers, and whether their keys are set | 200 |
| `GET /api/v1/system/status` | Version, mode, provider, limits, active runs | 200 |

### Start and follow a run

```bash
curl -X POST "http://localhost:8000/api/v1/campaigns" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"workflow": "ad-pack",
       "brief": {"product_name": "EcoSip", "product_description": "An insulated steel bottle.",
                 "target_audience": "Commuters", "goal": "Online sales",
                 "tone": "Friendly", "channels": ["Instagram"]}}'
```

The body has the `brief` and, if you like:

- `brand`: a brand profile. Every writer uses its voice, and its banned terms are refused.
- `sources`: up to 10 documents of your own, which research agents cite.
- `skip_steps`: optional steps to leave out.
- `max_llm_calls`, `max_total_tokens`, `max_wall_seconds`: these can lower the limits of the workflow,
  never raise them.

The answer has the id of the run, and its address in the header `Location`. Poll that address. The status
is `starting` until the first checkpoint is saved, and then that of the [run
lifecycle](ARCHITECTURE.md#run-lifecycle).

### Approve a step

A run that waits lists what a person has to decide in `awaiting_approval`, by step: the result as
Markdown and as `data`.

```json
{"step_id": "ads", "approved": true, "comment": "Shorter headline", "edited_data": {"variants": ["..."]}}
```

- Without `edited_data` the result is used as it is. With `"approved": false` the run is cancelled.
- `edited_data` is the whole `data` with your changes. It must meet the contract of the agent: field
  names, character limits, evidence that exists, and no banned term of the brand.
- An edit that breaks the contract gets 422 `invalid_edit` with every problem in `details`. The run keeps
  waiting.

## Campaigns

A campaign keeps its brief, its runs and every version of its texts. In the paths, `{id}` is a campaign
and `{text}` one of its texts.

Paths below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /campaign-types` | The types of campaign, and the texts that each writes | 200 |
| `POST /campaign-types/suggestions` | Let a model suggest a type for a complete `brief`. Changes no campaign. | 202 |
| `GET /campaign-types/suggestions/{suggestion_id}` | The suggestion, and its reason | 200 |
| `GET /brief-options` | The objectives, currencies and languages that a brief can name | 200 |
| `GET /campaigns` | A page of your campaigns. Filters: `search`, `status`, `workflow`, `archived`. `sort` is `updated`, `name` or `created`; `limit` is 1 to 100. | 200 |
| `GET /attention` | The campaigns that wait for you and why, most urgent first | 200 |
| `POST /campaigns` | Save a new campaign. The brief may have gaps. | 201 |

Paths below `/api/v2/campaigns/{id}`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET` | Brief, last run and the newest version of each text | 200 |
| `PATCH` | Change the name, type, brief, dates, skipped steps, brand or audience. Needs `revision`. | 200 |
| `DELETE` | Delete the campaign with everything in it. 409 while a run is active. | 204 |
| `GET /extent` | What a deletion would remove | 200 |
| `POST /duplicate` | A new draft with the same settings, sources, facts and landing page and, with `texts`, the newest texts. Dates, targets, results, approvals and the log stay behind. | 201 |
| `POST /archive` | Hide the campaign from the list | 200 |
| `POST /unarchive` | Show it again | 200 |
| `GET /plan` | The steps, texts, model calls and limits of a run with this brief. Calls no model. `fresh=true` is for everything again, `only=email` for one text. | 200 |
| `POST /generate` | Approve the plan of `revision` and start the run. Takes `fresh`, `only` and `expected_calls`. | 202 |
| `GET /run` | The last run alone: status, steps, and which texts are finished | 200 |
| `POST /resume` | Continue the last run | 202 |
| `POST /cancel` | Cancel the last run | 200 |
| `GET /strategy` | Audience, market, competitors, positioning and plan from the newest run that has them, each claim with its basis | 200 |
| `GET /export` | The brief and the newest version of every text. `format` is `md`, `html` or `json`. | 200 |
| `GET /activity` | What happened, newest first. `next` is the `before` of the next page. | 200 |

- **Nothing is overwritten.** A change names the `revision` or the `base_version` that it started from.
  If there is a newer one, the answer is 409 `conflict`; read it and decide again. In a team the message
  names the member who was first.
- **The brief** has six optional fields: `objective`, `budget` (`{"amount": 5000, "currency": "EUR"}`),
  `duration_weeks`, `key_messages`, `exclusions` and `language` (a tag such as `it`). `brief_options` of
  a campaign type says which of them it uses. `duration_problem` says when `duration_weeks` and the dates
  differ by a week or more; nothing is refused.
- **An incomplete brief** has no plan: 422 `incomplete_brief`, with the missing fields in `details`. A
  campaign whose brand was deleted has none either: 409, until you send another `brand_id` or `null`.
- **A run repeats only what has changed.** The plan marks a step that it takes over from an earlier run
  as `taken_over`, and `expected_calls` counts the others. A text that a person edited is read as edited,
  so what was made from it is written again. If nothing has changed, the plan is `up_to_date` and
  `generate` answers 409 ([ADR-051](decisions/0051-new-run-takes-over-valid-steps.md)).
- **Send the `expected_calls` that you approved.** An edit or another model can change the plan without a
  new `revision`. If the number differs, the answer is 409 and nothing starts.
- **Follow a run** with `GET .../run`, every 2 seconds while `running` is true. When `texts` has grown or
  the run has stopped, read the campaign again.
- **A suggested type** is advice ([ADR-072](decisions/0072-suggested-campaign-type.md)). Poll it until
  `running` is false. To use it, send its `workflow` and `leave_out` as `workflow` and `skip_steps` of a
  campaign. Without a usable answer `workflow` is null. The offline demo never suggests a type.
- **Pages.** `next` in an answer is the `cursor` of the next page, for the same `sort`. A campaign that
  changed in the meantime can come twice: the later one is right.

## Texts and versions

Paths below `/api/v2/campaigns/{id}/content/{text}`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET` | The text as `data` and as HTML, with its limits, notes and review. `version` for an older one. | 200 |
| `GET /versions` | Every version, newest first | 200 |
| `POST /versions` | Save an edit as a new version. Needs `base_version` and the whole `data`. Generating again adds versions too. | 201 |
| `POST /versions/{number}/restore` | Make an old version the newest one, as a copy. Needs `base_version`. | 201 |
| `GET /compare` | What changed from `old` to `new`, field by field and word by word | 200 |
| `POST /check` | The notes for a `data` that is not saved, and why it would be refused. Calls no model. | 200 |
| `POST /accepted` | Mark the words of a note as right | 201 |
| `DELETE /accepted/{accepted_id}` | Take that back | 200 |
| `POST /approval` | Approve the newest version. Needs `version`. | 200 |
| `DELETE /approval` | Take the approval of `version` back | 200 |

- **`outdated`** is true if something that the text depends on has changed: a field of the brief, the
  brand or the sources. `outdated_by` says which. It ends with a new version or a new approval.
- **An edit is checked** against the contract of the text. A refused one gets 422 `invalid_edit`, with
  the field in every problem: `emails.0.subject: String should have at most 150 characters`.
- **`limits` says what fits** in every field that can be written. `emails[].subject` stands for the
  subject of every email. In `cases` are the lengths that depend on another field; the first case that
  matches counts.
- **`notes` are advice from code**, each with a field and its words. If `can_accept` is true, a person
  can mark the words as right.
- **What was not checked is said.** If `word_rules` has a `message`, there are no rules for risky claims
  in this language, and no note does not mean no problem.
- **An approval belongs to a version.** `review` is about the newest one, so it is `draft` again after
  every edit. It is empty for texts that nobody publishes, such as the plan.

## Facts, sources and the launch check

Paths below `/api/v2/campaigns/{id}`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /facts` | The fact sheet, the figures in the brief, and where an older value of a fact still stands (`old_texts`, `old_brief`) | 200 |
| `POST /facts` | Add a fact. `replaces` names an older value to look for. | 201 |
| `PUT /facts/{fact_id}` | Change a fact. Needs `revision`. | 200 |
| `DELETE /facts/{fact_id}` | Remove a fact. Needs `revision` as a query. | 200 |
| `POST /facts/{fact_id}/replace` | Put the value into one text, as a new version. Needs `revision`, `content_id`, `base_version`. | 201 |
| `POST /facts/{fact_id}/replace-in-brief` | Put the value into the brief. Needs `revision`, `campaign_revision`. | 200 |
| `GET /sources` | The texts that the research reads as evidence, how much of each, and in which steps | 200 |
| `POST /sources` | Add one: `title`, `text`, and if you like `url` and `dated` | 201 |
| `PUT /sources/{source_id}` | Change one. Needs `revision`. | 200 |
| `DELETE /sources/{source_id}` | Remove one. Needs `revision` as a query. | 200 |
| `GET /launch` | The launch check, and the statuses that the campaign can get | 200 |
| `POST /status` | Set the campaign to `active`, `completed` or back to `planned` | 200 |
| `GET /brand-check` | Every rule of the brand, and whether the newest texts keep it. Calls no model. | 200 |
| `POST /brand-check` | Let a model judge the voice and the guidelines. Read the result with `GET`. | 202 |

- **Going live** needs `check`, the `digest` of the launch check that you read. If the check says
  something else by then, the answer is 409. With open points it also needs a `reason`, which the log
  keeps; without one the answer is 422 `invalid_edit`.
- **A source** has at most 20,000 characters; a longer one gets 422, and nothing is cut. The same address
  twice, or the same title where there is no address, gets 409. `url` is a note that the server does not
  open.
- **How much is read.** All sources share `read_limit` bytes of a request, with their titles and
  addresses. `read_characters` says how much of a source that leaves, from the start.
- **A change of a source raises the revision of the campaign.** Every answer has it as
  `campaign_revision`, for your next `PATCH` or `generate`.

## Brands and audiences

Paths below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /brands` | Your brand profiles | 200 |
| `POST /brands` | A new one | 201 |
| `GET /brands/{brand_id}` | One, with its `version` | 200 |
| `PUT /brands/{brand_id}` | Change it. Needs `base`, the `version` that you read. | 200 |
| `DELETE /brands/{brand_id}` | Delete it | 204 |
| `POST /brands/drafts` | Suggest a profile from a public page. Saves no brand. | 202 |
| `GET /brands/drafts/{draft_id}` | That suggestion | 200 |
| `GET /brands/{brand_id}/suggestions` | Words that people keep removing from the texts of the brand, and where | 200 |
| `POST /brands/{brand_id}/suggestions` | Decide about a `term`: `accept` bans it, `reject` does not. It is not suggested again. | 200 |
| `GET /audiences` | Your saved audiences | 200 |
| `POST /audiences` | A new one | 201 |
| `GET /audiences/{audience_id}` | One of them | 200 |
| `PUT /audiences/{audience_id}` | Change it. Needs `revision`. | 200 |
| `DELETE /audiences/{audience_id}` | Delete it | 204 |
| `GET /campaigns/{id}/audience-draft` | An audience from the brief and the personas of the last run. Saves nothing. | 200 |

- **A brand is a link.** A change counts at once for every campaign with its `brand_id`, and makes their
  texts `outdated`. Accepting a suggested term is such a change.
- **An audience is a copy.** Put its `brief_text` into the brief, and send `audience` with its `id` and
  `revision`. Later changes of the audience do not reach the campaign.
- **Model calls.** A brand draft, a brand check and a suggested type each take one model call, and a
  second one if the first answer cannot be read.

## Changes on request and the assistant

Paths below `/api/v2/campaigns/{id}`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /content/{text}/refine` | What can be changed: the `parts`, the model calls, and in `offers` what waits for a decision | 200 |
| `POST /content/{text}/refine` | Change the text, or one `part`, as `instruction` says. Needs `base_version`. | 202 |
| `POST /content/{text}/options` | Write 2 to 5 options for one `part`. Needs `base_version`. | 202 |
| `POST /content/{text}/options/{options_id}/pick` | Put an option into the text, as a new version. Needs `base_version`. | 201 |
| `POST /content/{text}/options/{options_id}/dismiss` | Drop all options of this offer | 204 |
| `GET /assistant` | The conversation, with the proposals of each answer | 200 |
| `POST /assistant/messages` | Ask a `question`; `about` is the id of the text that is open | 202 |
| `POST /assistant/retry` | Ask the last question again if it has no answer | 202 |
| `POST /assistant/stop` | Stop waiting for the answer | 200 |
| `POST /assistant/proposals/{proposal_id}/apply` | Carry out a proposal. Needs `revision`. | 200 |
| `POST /assistant/proposals/{proposal_id}/dismiss` | Note that you do not want it | 204 |
| `DELETE /assistant` | Delete the conversation. What was applied stays. | 204 |

- **A change on request** is a run of the campaign with `run.change` set; poll, resume and cancel it like
  any other. A part is a place in `data`, such as `emails.1.subject`, and everything outside of it stays
  word for word. If the text gets a newer version while the run writes, the result waits in `offers`
  ([ADR-061](decisions/0061-change-one-text-on-request.md)).
- **The assistant changes nothing itself.** Its answer is plain text with typed `proposals`:
  `change_brief`, `change_fact`, `refine_text` and `generate_text`. `change_fact` changes the fact sheet
  and no text. `apply` checks a proposal again and answers 409 if what it is about has changed;
  `outdated` says so in advance.
- **Follow an answer** by polling the conversation while the `state` of its last message is `working`.
  `failed` comes with `error`, and with `retry_after` in seconds if the provider named a time.

## Results

[RESULTS.md](RESULTS.md) explains what the numbers mean and how to set up the services.
`GET /api/v2/results/sources` lists the services that this server can ask, and what each `counts`:
`visits` or `totals`. Paths below `/api/v2/campaigns/{id}/results`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET` | The numbers by channel, day and text, with targets, test sizes, what `limits` them, and what may count twice (`overlaps`) | 200 |
| `POST /preview` | Read a CSV file and say what was understood. Saves nothing. | 200 |
| `POST /imports` | Save the rows of the file. `name` is a query. | 201 |
| `DELETE /imports/{import_id}` | Delete an import with its rows | 200 |
| `POST /sources/{source}/preview` | Ask `ga4`, `buffer` or `brevo`, and say what it knows. Saves nothing. | 200 |
| `POST /sources/{source}/imports` | Save it: the same body, with the `fingerprint` of the preview | 201 |
| `PUT /targets/{metric}` | Set a target: `{"value": 500}` | 200 |
| `DELETE /targets/{metric}` | Remove it | 200 |
| `GET /compare` | Compare the texts `first` and `second`, such as `ads-1-v1`. `rate` is `click`, `conversion` or `key_event`; `lift` is the smallest difference to look for, 0.05 to 2 (0.2 by default). | 200 |

### Import a file

Send the file itself as the body:

```bash
curl -X POST "http://localhost:8000/api/v2/campaigns/$ID/results/preview" \
  -H "X-API-Key: $KEY" -H "Content-Type: text/csv" --data-binary @week.csv
```

```csv
Day,Channel,utm_content,Impressions,Clicks,Conversions,Spend,Revenue
2026-12-29,Facebook,ads-1-v1,1200,31,2,14.50,58.00
```

- **Columns.** A day, a channel and one measure are the minimum. Other usual headings, such as `Date`,
  `Platform` or `Cost`, are read too. The preview says which column was read as what, and why a row is
  left out.
- **Dates.** If every date can be read in two ways, the answer is 422 `ambiguous_dates`. Send the file
  again with `day_first=true` or `false`.
- **The same rows twice** get 409. If two files have the same day and channel, the newer one counts, and
  deleting it brings the older rows back.
- **Empty means not measured.** A measure is `null` when a file or one of the added rows does not have
  it, or when it would be a division by zero. Write 0 where there was none.
- **Targets** for `spend`, `cpc` and `cpa` are ceilings, the others are goals. `ctr` and `cvr` are
  shares: 0.025 is 2.5%.
- **Incomplete numbers.** If a part of a number is missing, `measured` of its target is `null` and
  `known` is a lower limit. The state is `met` or `not_met` only if `known` already decides it, and
  otherwise `no_data`.
- **A comparison** is `not_enough` until both texts have the `needed` impressions, clicks or visits
  ([ADR-056](decisions/0056-results-from-imported-files.md)).

### Ask a service

Send the question to `preview`, show a person what it says, and save it with the `fingerprint` of that
preview. Google Analytics needs a period, such as
`{"first_day": "2026-12-01", "last_day": "2026-12-29"}`. Buffer and Brevo take an empty object, `{}`.

- **Visits and clicks are never added up.** `visits` and `key_events` come from the website, all other
  measures from the channels. `key_events_per_visit` can be above 1.
- **The newest answer counts**: of Google Analytics for each day that it covers, of Buffer and Brevo for
  each text in a channel. Earlier imports that it covers completely are deleted. A file and a service
  never replace each other.
- **A preview is kept for 15 minutes.** After that, saving asks the service again.
- **What is missing is said.** `left_out` has what belongs to no text or has no number, with the
  `reason`; it is never a 0. `limits` says what makes visits less sure. `namesakes` and `shared` warn
  that the visits of campaigns with the same name cannot be told apart.
- **What saving would change** is in `replaced`, and for Buffer and Brevo also in `dropped` and
  `incomplete`.
- **Nothing is saved in an error.** 400 `bad_request`: a period for Buffer or Brevo, none for Google
  Analytics, unusable settings, or an answer without a number. 409: the service says something else by
  then, or the same answer is saved already. 429: a limit for this service is reached. 502
  `source_failed`: no answer, or only a part of one.

## Links, calendar and files

Paths below `/api/v2/campaigns/{id}`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `PUT /landing-page` | The page that the links lead to: `{"url": "https://..."}` | 200 |
| `GET /links` | The tagged link of every ad, post and email | 200 |
| `GET /calendar` | The posts and emails by day | 200 |
| `GET /exports/{file}` | `ads.csv`, `social-calendar.csv`, `emails.zip` or `calendar.ics` | 200 |

- **`utm_content`** names the text and its version: `ads-2-v3` is the second ad in version 3. The same
  column of an import connects a row with its text.
- **CSV files** are UTF-8 with commas. A cell that a spreadsheet would run as a formula begins with `'`,
  and so does a formula after a semicolon, a tab or a line break inside a cell.
- **`emails.zip`** has an HTML and a text file for each email, and `emails.json` with subjects, days and
  links.
- **`calendar.ics`** needs the first day of the campaign (`dates.start`), or the answer is 409.
- **Every file says who wrote the text**, a model with its name or a model and a person, and whether the
  version is approved ([ADR-057](decisions/0057-files-for-other-tools.md)).

## Deliveries

Approved texts go to the [webhook](WEBHOOK.md), and single posts and emails to [Buffer and
Brevo](CONNECTORS.md). Paths below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /webhook` | Where approved texts go, and whether it works | 200 |
| `POST /campaigns/{id}/content/{text}/deliveries` | Send an approved `version` to the webhook | 202 |
| `GET /webhook/deliveries` | What was sent there and what waits, newest first | 200 |
| `POST /webhook/deliveries/{delivery_id}/repeat` | Send one again | 202 |
| `GET /connectors` | Whether Buffer and Brevo are connected, and what is wrong with a key | 200 |
| `GET /campaigns/{id}/content/{text}/parts/{part}/buffer` | What would go to Buffer for this post of `version`, and the channels | 200 |
| `POST /campaigns/{id}/content/{text}/parts/{part}/buffer` | Send it: `version`, `channel_id`, and `due_at` to schedule it | 202 |
| `GET /campaigns/{id}/content/{text}/parts/{part}/brevo` | What would go to Brevo for this email of `version`, and the senders | 200 |
| `POST /campaigns/{id}/content/{text}/parts/{part}/brevo` | Send it as a draft: `version`, `sender_id` | 202 |
| `GET /campaigns/{id}/deliveries` | The last delivery of every post and email, for each version, channel and sender | 200 |
| `GET /deliveries` | Everything that was sent, newest first | 200 |

- `{part}` counts from 1. Lists take `limit` (1 to 100), and `next_before` is the `before` of the next
  page.
- A delivery is `waiting`, `delivered`, `failed` or `unknown`. `unknown` means that it may have arrived:
  nothing is repeated, and a person has to look.
- If this version is there already or may be, a request gets 409. With the id of that delivery as
  `after`, it makes a second one.
- `only_draft` of a channel says why a post cannot be scheduled there. `due_at` has to be on the day of
  the post.

## Runs

Every run of yours, also those of `/api/v1` and, for the local user, those of the command line. Paths
below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /runs` | Your runs with their campaigns, newest first. `status` filters, `next` is the `cursor` of the next page, and `unreadable` names records that cannot be read. | 200 |
| `GET /runs/{run_id}` | The steps with time, models, calls, tokens, retries and errors, and what the run can do next | 200 |
| `GET /runs/{run_id}/steps/{step_id}` | The result of a step, its claims with their sources, its review and each model call | 200 |
| `POST /runs/{run_id}/steps/{step_id}/approve` | Approve a step that waits. `data` is the whole result with your changes. | 202 |
| `POST /runs/{run_id}/steps/{step_id}/reject` | Reject it, which cancels the run | 200 |
| `POST /runs/{run_id}/pause` | Stop after the steps that are running | 202 |
| `POST /runs/{run_id}/resume` | Continue a run | 202 |
| `POST /runs/{run_id}/cancel` | End it for good | 200 |
| `DELETE /runs/{run_id}` | Delete the record of a run that belongs to no campaign, if `can_delete` is true. 409 while it executes. | 204 |

- **`interrupted`** is the status of a run that the record calls running but no program executes, for
  example after a restart. It can be resumed from its last checkpoint. `/api/v1` still says `running`.
- **`elsewhere`** means that another program on the same data executes the run: a second server or the
  command line. Only there can it be stopped.
- **A pause** does nothing in a run without a step left to start. One that waits for an approval keeps
  waiting.

## Learning and settings

Paths below `/api/v2`:

| Method and path | What it does | Success |
| --- | --- | --- |
| `GET /learning` | `writing`: how much of the texts of each agent and prompt version people kept. `critic`: how often its verdict was theirs. | 200 |
| `GET /settings` | Provider, fallbacks, models, which keys are set, the limits, and what the provider may do with your data | 200 |

- **Learning** counts the newest 200 approved texts, without a model. A share is empty with fewer than
  `needed` texts ([ADR-067](decisions/0067-counting-what-people-change.md)).
- **Settings** cannot be changed here. No part of a key is in the answer, and the folders of the data are
  in it for the local user only.

## Limits

| Limit | Setting | Default | When exceeded |
| --- | --- | --- | --- |
| Requests per minute, per key | `CF_API_RATE_LIMIT` | 120 | 429 |
| Requests per minute of the campaign app, per user or member | Five times `CF_API_RATE_LIMIT` | 600 | 429 |
| Starts of model work per minute, per key | `CF_API_RUN_LIMIT` | 10 | 429 |
| Background runs at once, per process | `CF_API_MAX_ACTIVE_RUNS` | 4, and as many answers of the assistant | 503, `Retry-After: 30` |
| Size of a request body | `CF_API_MAX_BODY_BYTES` | 2,000,000 bytes | 413 |
| Wrong keys per minute, per client address | - | 10 | 429, also for the right key |
| Attempts to sign in for one email address in 15 minutes | - | 10 | 429, also for the right password |
| Attempts to sign in and uses of a link per minute, per client address | - | 20 | 429 |
| Passwords that are compared at once | - | 2, and 8 that wait | 503 |
| Google Analytics, questions per hour: per key, per server | - | 30, 100 | 429 |
| Buffer, requests for results: per key in an hour, per key in 24 hours if several keys share the server, per server in 24 hours | - | 10, 15, 30 | 429 |
| Brevo, requests for results per hour: per key, per server | - | 30, 60 | 429 |
| Posts of Buffer and emails of Brevo in one answer | - | 60, 20 | `more` counts the others |
| Websites read at once for brand drafts, per key | - | 2 | 503 |
| Campaigns, saved audiences, custom workflows per key | - | 1,000, 200, 50 | 503 |
| Brands per key | - | 100 | 400 `error` |
| Members of a team | - | 50 | 503 |
| Versions of one text | - | 500 | 503 |
| Facts, sources, words marked as right, imports per campaign | - | 200, 10, 1,000, 50 | 503 |
| Rows, and different channels, in one import | - | 20,000, 1,000 | 422 |
| Deliveries that wait, per key: webhook, and Buffer with Brevo | - | 1,000 each | 503 |

- Every 429 has `Retry-After`.
- A start of model work is a run, resuming or approving one, a change on request, options, a question to
  the assistant, its proposal, a brand check, a brand draft or a suggested type.
- A team counts as one key, together with the key of the same campaigns. Only the requests of the
  campaign app are counted for each member.
- An IPv6 address counts by its /64 network. Behind a proxy, set `FORWARDED_ALLOW_IPS`, or all clients
  count as one ([DEPLOYMENT.md](DEPLOYMENT.md)).
- Counters are in the memory of the process. They start again with it, and the API is designed for one
  process ([ADR-009](decisions/0009-threads-not-asyncio.md)).

## Errors

Every error has the same shape:

```json
{"error": {"type": "not_found", "message": "Run 'run-x' not found.", "details": [], "request_id": "5f0c..."}}
```

| Status | `type` | Typical cause |
| --- | --- | --- |
| 400 | `bad_request` | A step that cannot be skipped, an input that the workflow does not take, the id of a built-in workflow |
| 400 | `error` | Another refusal of the program, such as a brand over the limit |
| 401 | `unauthorized` | Missing or wrong key, no keys configured, or a session that has ended |
| 403 | `missing_header` | A change with a session cookie, or a sign-in, without `X-CF-Client` |
| 403 | `forbidden` | The role of the member does not allow it |
| 403 | `wrong_password` | The address and the password do not belong together, or the current password is wrong |
| 403 | `provider_not_allowed` | `CF_FREE_ONLY` refuses the configured provider |
| 404 | `not_found` | It does not exist, or belongs to another key |
| 409 | `conflict` | A change from an older revision or version, or an illegal change of state, such as cancelling a completed run. Nothing has changed. |
| 413 | `too_large` | The body is over the limit |
| 422 | `invalid_request` | A malformed body. `details` lists every problem. |
| 422 | `invalid_workflow` | A definition that fails validation, also when a stored run is resumed or approved |
| 422 | `invalid_edit` | Data that breaks the contract of a text, a fact that cannot be read as its kind, a missing `reason`, or no room for another banned term |
| 422 | `incomplete_brief` | The brief has gaps. `details` names the fields. |
| 422 | `unreadable_file` | An imported file that cannot be understood as a whole |
| 422 | `ambiguous_dates` | Dates that can be read in two ways. `details` has an example. |
| 422 | `weak_password` | A new password that does not meet the [rules](SECURITY.md#members-of-a-team) |
| 422 | `invalid_address` | A landing page or the address of a source that people cannot open |
| 429 | `rate_limited` | A limit of the key, the team, the client or the server |
| 502 | `service_error` | Buffer or Brevo refused a request or did not answer |
| 502 | `source_failed` | A service that was asked for results gave none |
| 503 | `at_capacity` | Too many runs at once, or a limit on what can be stored |
| 500 | `unreadable_run` | The record of a run is damaged, or a newer version wrote it |
| 500 | `storage_error` | The campaign database is locked, full or damaged |
| 500 | `internal_error` | An unexpected error. No internals are returned. |
| 4xx | `http_error` | What the web framework refuses, such as an unknown method (405) |

Secrets are redacted from messages. Every answer has the header `X-Request-ID`, with the same id as
`request_id`. The server makes it and ignores one that a client sends. The log lines of the request, and
of a run that it starts, carry it too.

## Notes

- **Headers of lists.** `GET /api/v1/executions` has `X-Total-Count`, and in `X-Unreadable-Count` how
  many stored runs cannot be read. `GET /api/v1/workflows` names stored workflows that are not valid, for
  example because a plugin is missing, in `X-Invalid-Workflows`; `GET /api/v1/workflows/{workflow_id}`
  answers 422 with the problems.
- **Two servers on the same data.** Only the process that executes a run can cancel it. The other shows
  it as running and answers 409.
- **Example client:** [`examples/api_client.py`](../examples/api_client.py).
