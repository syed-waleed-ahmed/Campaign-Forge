# Changelog

This file lists the notable changes of each version. It follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.1.3] - 2027-01-02

### Changed

- The documentation is rewritten. The README is an overview with a quickstart, details have pages of
  their own, and there is an [index](docs/README.md).
- Each decision record has a file of its own in [`docs/decisions/`](docs/decisions/README.md), in place
  of `docs/DECISIONS.md`.
- [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) lists every setting with its default.

### Fixed

- `campaign-forge agents list` left out the names of optional inputs. It shows them in brackets.

## [3.1.2] - 2027-01-01

### Changed

- "Interrupted" always means that the program that executed a run has stopped. The app no longer asks
  about other programs before it resumes such a run.

### Fixed

- The app let people resume, cancel or delete a run that the command line was executing. It shows such a
  run as running and leaves it alone until the command ends.
- `runs resume`, `runs approve` and `runs cancel` refuse a run that a server executes.

## [3.1.1] - 2026-12-31

### Added

- The record of a run that belongs to no campaign can be deleted, in the app and with
  `DELETE /api/v2/runs/{id}`. Only an owner, the user of the computer and an API key may do that.
- A text whose critic had doubts says so where it is approved, with the score and a link to the review.
  The API has it as `critic` and `critic_passed`.
- `CF_PROVIDER_REQUESTS_PER_MINUTE` sets the requests a minute to one model of a provider, for a paid
  tier. `0` switches the wait off.

### Changed

- Requests to Gemini wait for their turn within the free limit of each minute, instead of failing with
  HTTP 429 first. A step can wait up to about a minute.

## [3.1.0] - 2026-12-31

**To upgrade,** start the new version once. It adds columns to the database and first writes a copy next
to the file, named `campaign_forge.db.v12-<time>.bak`. An older version can open only the copy.

### Added

- Steps to give the app of one computer a public HTTPS address with Tailscale Funnel
  ([Deployment](docs/DEPLOYMENT.md)).
- `CF_API_HSTS_SECONDS` lets the server send `Strict-Transport-Security`, for a proxy that cannot add the
  header. It is off by default.

### Changed

- In a team, the message names the member who was first when a change is refused or a text was sent
  before.

### Fixed

- The message about a refused change to a campaign could name the wrong member, or nobody.
- Stored messages of Buffer and Brevo could contain an IP address. They no longer do. What an earlier
  version stored stays as it is.

### Security

- The limits on wrong API keys and on sign-in attempts count an IPv6 client by its /64 network. A client
  could avoid them with a new address for each attempt. The limit of ten attempts for one account in 15
  minutes was not affected.

## [3.0.0] - 2026-12-31

**To upgrade,** start the new version once. It changes the database and first writes a copy next to the
file, named `campaign_forge.db.v11-<time>.bak`. An older version can open only the copy. If you used the
Streamlit app, see "Removed".

### Added

- **Teams.** Several people work on the same campaigns, each with a password and a role: viewer, editor,
  approver or owner. `campaign-forge members add-owner` makes the first owner
  ([Deployment](docs/DEPLOYMENT.md)). Work alone, with the link of `serve` or an API key, stays as it
  was.
- The history, approvals, versions, questions to the assistant and deliveries say who it was.
- `GET /api/v2/session` has the name, the role and the permissions of its user.
- `campaign-forge memory delete <id>` deletes one note or one entry of the history.
- Benchmarks of nine repeated live campaigns, and of what sources change in the texts
  ([Benchmarks](docs/BENCHMARKS.md)).

### Changed

- `campaign-forge memory forget` also deletes the members of a team.

### Removed

- **Breaking: the Streamlit app,** with the extra `ui`, the module `campaign_forge.ui` and its public
  demo. Use the campaign app (`campaign-forge serve`) for campaigns and runs, `execute` and `runs` for
  any workflow, `workflows` and `agents list` for the catalog, `bench` for the Evaluation Lab, and the
  [preview](https://syed-waleed-ahmed.github.io/Campaign-Forge/) to look at the app.
- **Breaking: the download of a single run** as Markdown, JSON or HTML. Use
  `campaign-forge runs show <id> --json`, or download the campaign.
- **Breaking for code that imports the package:** `campaign_forge.services.live`, `RunSlots`,
  `LiveQuotaError`, the argument `slots` of `RunService`, the argument `limits` of its `resume` and
  `approve`, `run_markdown`, `run_json`, `run_html` and `SIMULATED_NOTICE` in `campaign_forge.exports`,
  and `bundled_baseline` in `campaign_forge.services.lab`.
- The settings `CF_UI_MODE` and `CF_LIVE_*`. They are ignored if they are still set.

## [2.5.0] - 2026-12-30

### Added

- **Sources of a campaign.** Paste a customer interview, survey notes or a page, or choose a `.txt` or
  `.md` file. The research cites them, and the page Strategy shows which finding rests on which source.
  In the API: `/api/v2/campaigns/{id}/sources`.
- A model can suggest the type of a campaign and the steps to leave out. You decide. In the API:
  `POST /api/v2/campaign-types/suggestions`, and `skip_steps` of a new campaign.
- Results of the posts and emails that went to Buffer and Brevo, as totals ([Results](docs/RESULTS.md)).
- A note when a file and a service have numbers for the same channel or text.
- `outdated_by` in the strategy of the API says what has changed since.
- `evals/repeat_campaigns.py` repeats live campaigns and reports the median and the range.

### Changed

- Research reads all of your sources, which share 6,000 bytes of a request, and says which one was cut.
  Before, each was cut after 700 characters.
- The fact checker reads the part of a long source that fits the claim.
- The planner no longer proposes a workflow that needs more than a brief, and leaves out only steps that
  it was offered.
- In `/api/v2`, results say what they count: `visits` or `totals`. A question to Google Analytics without
  days gets 400 instead of 422.

### Fixed

- With two servers on the same data, a brand draft that one of them was writing looked stopped in the
  other.
- The tag of a text with a name of more than 41 characters was not recognised in results.
- A single day in the chart of the results was hard to see.

## [2.4.0] - 2026-12-30

**To upgrade,** import `examples/n8n_webhook.json` again if you use the n8n workflow. The old one could
report a message as delivered that n8n had refused or never checked.

### Added

- **Buffer and Brevo.** Approved posts go to Buffer, as drafts or for their day, and approved emails to
  Brevo as drafts. Set `CF_BUFFER_API_KEY` or `CF_BREVO_API_KEY` ([how](docs/CONNECTORS.md)).
- **Google Analytics.** The page Results gets the visits of your tagged links. It needs the extra
  `[google]`, `CF_GA4_PROPERTY_ID` and `CF_GA4_KEY_FILE` ([how](docs/RESULTS.md)).
- `GET /api/v2/deliveries` lists everything that was sent.
- Key events per visit in comparisons, and visits and key events as targets.

### Changed

- The page Webhook is called Deliveries. Its old address leads there.

### Fixed

- The n8n example works in n8n as it is installed, and refuses a wrong signature with 401.
- Closing a dialog lost the keyboard focus.
- A file with results could not be imported again after a newer one had replaced some of its rows.
- Tables and examples on the page Results were cut off on narrow and wide screens.

## [2.3.0] - 2026-12-30

### Added

- The calendar of a campaign shows weeks as well as a list of days.
- A choice of light or dark colours, or those of the system.
- The claim rules for Italian are in use.
- The build of the campaign app contains the licences of its packages.

### Changed

- The campaign app has a new look, with the main pages at the side and a menu on a phone.
- Added text in a comparison is green instead of blue.

### Removed

- `AgentRegistry.unregister`. Use `disable` and `enable`.
- `requirements.txt` in the root. Install with `pip install .`.

### Fixed

- Texts, posts and emails were listed in a different order from one campaign to the next.
- A longer Italian text without a language in its brief was said to be read by the English rules only.

## [2.2.1] - 2026-12-29

### Fixed

- After a version was restored, the keyboard focus could go to the top of the page.

## [2.2.0] - 2026-12-29

**To upgrade:**

- Use Python 3.11 or newer.
- Replace API keys in `CF_API_KEYS` that have fewer than 8 characters. The server refuses to start with
  one.
- Start the new version once. It adds tables to the database and first writes a copy next to the file,
  named `campaign_forge.db.v0-<time>.bak`. Version 2.1 can still open the file.

### Added

- **The campaign app** in `web/`, started with `campaign-forge serve` or from the Docker image: briefs,
  plans, texts, versions, comparison, restore and export. It works with the keyboard and on a phone.
- **Campaigns** that keep their brief, their runs and every version of their texts. You approve the plan
  before anything is generated, and a change from an older state never overwrites a newer one. Campaigns
  can be searched, copied, archived and deleted.
- **A form for every text,** with the limits of its platform, a preview, and notes while you type.
- **A fact sheet.** A price, date or number that is neither there nor in the brief gets a note. A changed
  fact is corrected in every text with one click. Words such as "leak-proof" or "certified" without a
  basis get a note too.
- **Approval and a launch check** of all texts, with campaign dates and a history.
- **Changes on request** for one text or a part of it, and several options to choose from. Everything
  else stays word for word.
- **An assistant** that answers from the data of a campaign and proposes changes that you apply.
- **New runs repeat only what no longer holds.** The plan shows which steps are taken over.
- **Optional fields of the brief:** objective, budget, duration, key messages, exclusions and one of 52
  languages for the texts.
- **Brands and audiences:** brand profiles in the app, a brand check rule by rule, required sentences, a
  brand draft from a website, suggested banned words and saved audiences.
- **Results** from CSV reports with targets and comparisons, tagged links, and a calendar with an
  iCalendar file.
- **Files for other tools:** ads and posts as CSV, emails as a ZIP. Every file says who wrote the text
  and whether it is approved.
- **A webhook** for approved texts, off by default ([how](docs/WEBHOOK.md)).
- More phrases that need proof: price reductions, stock, customers, ratings and generic green claims
  ([claim rules](docs/CLAIM_RULES.md)). `campaign-forge claims` measures the rules.
- Gemini works with only a key (`CF_PROVIDER=gemini`).
- `campaign-forge backup` and `restore` keep everything in one file.
- `/api/v2` for campaigns, runs, strategy, settings and browser sessions ([HTTP API](docs/API.md)).
- Runs can be paused, and a waiting result can be edited when it is approved (`edited_data`).
- `X-Request-ID` on every answer, `CF_LOG_FORMAT=json`, and `limit` and `offset` for
  `GET /api/v1/executions`.
- `campaign-forge bench --dataset revision` checks how a model revises a text.
- A public preview of the app without a server.

### Changed

- **Breaking: Python 3.11 is the oldest supported version.**
- **Breaking: the Python names `JudgeVerdict`, `rubric_score` and `rubric_for` are gone.** The critic
  answers yes/no questions, and code computes the score. Saved reviews still open.
- The critic uses another model than the writer if the provider has one, and reads your sources.
- Groq and Gemini enforce the JSON Schema of an answer. `CF_STRICT_SCHEMA=false` switches this off.
- A listed fallback provider also answers when the first one is overloaded or times out.
- An agent gets only the parts of the brief that it needs. A run that was paused before the upgrade
  repeats some of its steps.
- The Docker image serves the campaign app at `/`, and `compose.yaml` names it `campaign-forge`.
- `memory forget` also deletes campaigns, audiences and custom workflows.
- The brand check of a workflow fails for a missing required sentence or a broken guideline.
- The audience of a brief can have 2,000 characters instead of 500.

### Fixed

- The bodies of emails and other fields were missing in the app, the report, and the Markdown and HTML
  downloads.
- Tokens of cut-off and withheld answers were not counted, so a run could exceed its limit.
- A revision started without its draft and replaced it even with a lower score.
- A finished text was lost when only its review failed.
- Writers ignored the brand, invented properties of the product, and repeated one body in several emails.
- Ads and posts were written for channels that take none, such as ads for "email".
- Custom workflows were lost when the API restarted. `DELETE /api/v1/workflows/{id}` deletes one.
- One damaged run file hid the whole list of runs. Long lists are also much faster.
- A second server on the same data could start a run that the first one was executing.
- A fallback provider without a key turned a rate limit into a failed run.
- `CF_PROVIDER=mistral`, `cloudflare` or `openai` without a model asked for a model of Groq. The run
  stops with a clear message.
- A locked memory database could mark a finished run as failed.
- Reading a run on Windows could fail while it was being saved.
- A product name of more than 103 characters failed a campaign at its last step.
- Requests with very large numbers, broken emojis or deeply nested lists got an internal error. They get
  422 or 400.

### Security

- **Keys and prompts of Gemini, Mistral or OpenAI were sent to Groq's address** when `CF_PROVIDER` was
  set without `CF_BASE_URL`. Each provider uses its own address, and the address of a different provider
  is refused.
- The API checks the key before it reads a body, refuses a body over 2 MB (`CF_API_MAX_BODY_BYTES`), and
  limits wrong keys to 10 a minute for each address.
- Deleted texts stayed in the free space of the database file. They are written over at once, and
  `memory forget` removes what earlier versions left.
- A page given as a source is fetched from the address that was checked, within a minute and without
  compression. A changed DNS answer could lead into a private network, and a small compressed answer
  could fill the memory.
- `/docs` loads one exact version of Swagger UI, which the browser verifies.
- Every answer of the API has security headers, and server logs are redacted.
- Errors no longer show the path of a file on the server.

## [2.1.7] - 2026-12-25

### Changed

- The accessibility statement is `docs/ACCESSIBILITY.md`. The finished build plans left `docs/` and stay
  readable in the tag `v2.1.6`.

### Fixed

- A tab-separated file with an empty first header cell moved every column name by one.
- A run that was cancelled while it started or resumed could go on.
- Demo mode and offline benchmarks could follow the routing settings of the environment.
- The retries in a benchmark report missed some pauses.
- With `CF_RUN_STORE=sqlite`, the command line named the wrong place for the runs.

### Security

- Every configured secret is redacted in the `error` field of a run. Only text in the shape of a key was
  before.

## [2.1.6] - 2026-12-25

### Fixed

- JSON files in the Windows encoding or UTF-16 are read, and an unreadable one gives a clear message.
- A JSON file with an invalid byte is refused instead of used with a replaced letter.
- A CSV with its own `sep=;` line could be refused near the limit of 20,000 characters.
- The API answers 409 or 422 to a resume or an approval that is not possible. It answered 202 before.

## [2.1.5] - 2026-12-25

### Fixed

- In a CSV longer than 20,000 characters, the rows left out also decide how its numbers are written. A
  spend of `1.234` could be read as 1234.

## [2.1.4] - 2026-12-24

### Fixed

- Numbers in CSV files were misread: quoted thousands such as `"10,000"`, and decimal commas such as
  `12,50`. Cells separated by semicolons, tabs or bars are supported, and a file that mixes both ways to
  write numbers is refused.
- Only the first 199 rows of a CSV were used, without a notice. Files are used up to 20,000 characters,
  and the report says how much was used.
- "Total" rows were counted as a channel, and conversions lost their fractions.
- CSV and JSON files that Excel or Windows saved lost their first column or their umlauts.
- Brands with similar names, such as Müller and Möller, overwrote each other.
- On the public demo, a resumed run got a new budget each time.
- A run could be resumed while it was still executing.

### Security

- A deliverable no longer loads images from other sites. They appear as links.

## [2.1.3] - 2026-12-24

### Added

- The evaluation check `nothing_left_out` reports items that were left out.

### Fixed

- One ad, post or repurposed piece over a hard limit no longer removes all others. The ones that fit are
  kept, and the report names the rest.

## [2.1.2] - 2026-12-23

### Changed

- `CF_LIVE_DAILY_RUNS` defaults to 4 instead of 5, because Groq's free limit is 100 requests a day for
  each model.

## [2.1.1] - 2026-12-22

### Changed

- The development tools are Ruff 0.17.8 and mypy 2.5.0.

### Fixed

- The app on Streamlit Community Cloud could keep running the previous release after an update.

## [2.1.0] - 2026-12-22

### Changed

- The Streamlit app has a design of its own, with a light and a dark theme, and shows the workflow graph
  with the status of each step.
- New Run ends with a summary of the plan to approve.
- The app needs Streamlit 1.65 or later.

### Fixed

- Headings inside quotes, lists and code of a deliverable were moved wrongly.

## [2.0.2] - 2026-12-14

### Added

- An accessibility statement.

### Changed

- **The repository is called `Campaign-Forge`** instead of `Multi-Agent-Workflow`. GitHub redirects the
  old addresses.

### Security

- CI has read-only access to the repository and pins every action to a commit.

## [2.0.1] - 2026-11-11

### Changed

- The package metadata links the changelog, the documentation and the demo.

### Fixed

- The list of runs in the Run Inspector said "running" after a run had finished.

## [2.0.0] - 2026-11-11

Campaign Forge 2.0 is a multi-agent platform on free tiers: 28 agents, 14 workflows, a planner, a critic,
memory and research with evidence. The command line and the Python API of version 1 stay, with one change
in 2.0.0b1.

### Added

- `campaign-forge plan` shows which workflow the planner chooses, and `execute auto` runs it.
- Live mode in the public demo, with limits for each run and each day.
- Example outputs, a deployment guide, a code of conduct and a security policy.

### Fixed

- The command line failed on characters that a Windows console cannot show.

### Security

- Hidden characters, bare marker phrases and chat-template tokens are removed from untrusted text, and
  the injection set has 14 cases.
- A key inside an unexpected error could reach the record of a run. All recorded errors are redacted.

## [2.0.0rc1] - 2026-11-11

### Added

- 13 agents for strategy, analytics, content, SEO and safety.
- The workflows `seo-content-pack`, `performance-review`, `product-launch`, `landing-page`,
  `content-repurpose`, `ecommerce-campaign` and `b2b-campaign`.
- The Evaluation Lab: `campaign-forge bench` with datasets, reports and baselines.

## [2.0.0b1] - 2026-11-11

### Added

- **A workflow engine** with parallel steps, conditions, reviews, approvals, budgets, checkpoints, pause
  and resume.
- **A provider layer** for Groq, Gemini, Mistral and Cloudflare Workers AI, with routing for each agent,
  explicit fallbacks and a simulated provider (`CF_PROVIDER=fake`).
- **15 agents** with typed results, and the workflows `full-campaign`, `ad-pack`, `social-calendar`,
  `email-sequence`, `competitor-report`, `brand-kit` and `classic-campaign`.
- **Research with evidence** from Wikipedia, optionally Tavily, and your own files and URLs. Citations
  are checked against what was retrieved.
- **Memory** in SQLite: brand profiles, campaign history and notes, with full-text search.
- **An HTTP API** (extra `[api]`) with API keys, limits, an OpenAPI schema and a Docker image.
- **A Streamlit app** (extra `[ui]`) with a public demo.
- The commands `agents`, `workflows`, `execute`, `runs` and `memory`, and exports as Markdown, JSON and
  HTML.
- Python 3.13 is supported.

### Changed

- **Breaking: `CF_FREE_ONLY` also applies to `run`, `batch` and `CampaignWorkflow`.** To use a paid
  provider such as OpenAI, set `CF_FREE_ONLY=false`.
- API keys in `Settings` are `SecretStr`. Read them with `settings.api_key` or `settings.secret(name)`.
- `openai` is limited to versions below 3.

### Fixed

- The default model is `qwen/qwen3.8-27b`, because Groq retired `llama-3.1-8b-instant`.
- Long answers are routed to a model that can write them instead of being cut off.
- Invalid command line values such as `--workers -1` give a clear message.
- `campaign-forge batch` saves each campaign as soon as it finishes.
- Empty or degenerate results of the art director and the manager are asked for again.

### Security

- Untrusted text is framed as data in every prompt, and secrets are redacted in logs and provider errors.
- URLs of sources are checked against private addresses on every redirect.

## [1.1.0] - 2026-07-05

### Added

- Limits on the length of every field of a brief and on the number of channels.
- A malformed answer of the copywriter is asked for once more.
- An answer that is cut off at the token limit raises `LLMError`.
- Evaluations with a corpus of difficult briefs, offline or live.

### Changed

- `CampaignResult.save()` accepts a string path and never overwrites a file.

### Fixed

- Results with the same name and second overwrote each other in a batch.

## [1.0.0] - 2026-07-05

### Added

- The first release as a package, with the commands `campaign-forge run` and `batch`.
- Typed models for briefs and results, and a client with retries and timeouts.
- `CampaignWorkflow.run_batch()` for several campaigns at once, where one failure does not stop the
  others.
- Results as Markdown and JSON files, and settings from the environment or `.env`.

### Changed

- A missing key is reported when a model is called, not on import.

[Unreleased]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.1.3...HEAD
[3.1.3]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.1.2...v3.1.3
[3.1.2]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.1.1...v3.1.2
[3.1.1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.1.0...v3.1.1
[3.1.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.5.0...v3.0.0
[2.5.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.2.1...v2.3.0
[2.2.1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.7...v2.2.0
[2.1.7]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.6...v2.1.7
[2.1.6]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.5...v2.1.6
[2.1.5]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.4...v2.1.5
[2.1.4]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.3...v2.1.4
[2.1.3]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.2...v2.1.3
[2.1.2]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v2.0.2...v2.1.0
[2.0.2]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v2.0.2
[2.0.1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v2.0.1
[2.0.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v2.0.0
[2.0.0rc1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v2.0.0rc1
[2.0.0b1]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v2.0.0b1
[1.1.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v1.1.0
[1.0.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v1.0.0
