# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.1.2] - 2027-01-01

### Fixed

- A run that the command line executes is now safe from the app. `execute`, `runs resume`, `runs approve`, `runs cancel` and a live `bench` did not tell a server on the same data that they work on a run. The app called such a run "Interrupted, or runs elsewhere", and let a person resume it, which paid for steps twice, cancel it, which did not stop it, or delete its record, which the command then wrote again. The app now shows it as running and leaves it alone until the command ends ([ADR-082](docs/DECISIONS.md)).
- The commands `runs resume`, `runs approve` and `runs cancel` refuse a run that a server executes. Before, both programs wrote the same record.

### Changed

- "Interrupted" now always means that the program that executed the run has stopped. The app no longer asks whether another program works on the run before it resumes one.

## [3.1.1] - 2026-12-31

### Added

- The record of a run that belongs to no campaign can be deleted: on the page of the run, after a question, and with `DELETE /api/v2/runs/{id}`. A suggested type is asked for before its campaign exists, so its run stayed in the list of runs for good, also after the campaign was deleted. The same holds for a drafted brand and for a run of the command line or of API v1. Only an owner, the user of the computer and an API key can delete one, and not while it executes. The record of a campaign's run still goes with the campaign ([ADR-080](docs/DECISIONS.md)).
- A text says where it is approved that the critic of its run had doubts: the score, the limit, and a link to the review. The list of texts marks such a text. Before, only the page of the run had the score, so a person could approve ads that had scored 0.60 with a limit of 0.70 without ever seeing it. It is advice of a model and blocks nothing. In the API, a text has `critic`, and each text of a campaign has `critic_passed` ([ADR-081](docs/DECISIONS.md)).
- `CF_PROVIDER_REQUESTS_PER_MINUTE`: the requests a minute to one model of a provider, for a paid tier. `0` switches the wait off.

### Changed

- A request to a Gemini model waits for its turn when the free tier has had its requests of the minute: 15 for a Flash-Lite model, 5 for a Flash model. Before, a full campaign could send a 16th request within a minute. Google refused it with HTTP 429, and the request used one of its tries and waited for the next one. A step can now wait up to about a minute for its turn, and the log says so ([ADR-079](docs/DECISIONS.md)).

## [3.1.0] - 2026-12-31

### Added

- A way to give the app of one computer a public HTTPS address with Tailscale Funnel, for a small team without a server of its own. [DEPLOYMENT.md](docs/DEPLOYMENT.md#online-from-your-computer) has the steps and what a test on 2026-12-31 measured ([ADR-078](docs/DECISIONS.md)).
- `CF_API_HSTS_SECONDS`: the server sends `Strict-Transport-Security` on answers to requests over HTTPS, for a proxy that cannot add a header. It is off by default, and the header stays the duty of the proxy.

### Changed

- The first start with an existing database adds a column to five tables, for the name of the member who changed a campaign, a fact, a source, an audience or a brand last. Before that, it writes a copy next to the file, such as `campaign_forge.db.v12-20270105T101500.bak`. An older version cannot open the file afterwards, only the copy.
- A post or an email that is in Buffer or Brevo already is still not sent a second time by accident. In a team, the message now names the member who sent it.
- A change to a fact, a source, an audience or a brand is still refused if somebody else changed it first. In a team, the message now names that member, and the app shows it. The message for a fact no longer repeats the value: the fact sheet has it.

### Fixed

- A change to a campaign that is refused because somebody else was first could name the wrong member, or nobody: after a change to a source or to the saved audience alone, and when the first run of a draft was started after the change. The message now names the member who changed the campaign last.
- What is stored of the words of Buffer or Brevo, with a failed delivery and in the history, has no IP address in it any more. Before, it kept one for whoever had the server alone at that moment, and it could still be read there after another API key or team was added. Who has the server alone still sees the address in an answer, such as when the dialog opens. What an earlier version stored stays as it is.

### Security

- The limits on wrong API keys and on attempts to sign in count an IPv6 client by its /64 network. Before, a client could take a new address of its own network for every attempt, and the limit never refused it. The limit of ten attempts for one account in 15 minutes did not depend on the address and held.

## [3.0.0] - 2026-12-31

### Added

- A small team can work on the same campaigns. Everybody signs in with a password and has a role: a viewer reads, an editor writes and generates, an approver also approves and sends, and an owner also deletes campaigns and manages the members. `campaign-forge members add-owner` makes the first owner, who invites the others in the settings with a link. The app sends no email ([how to start](docs/DEPLOYMENT.md#a-team), [ADR-073](docs/DECISIONS.md)).
- The history, an approval, a version, a question to the assistant and a delivery to the webhook, Buffer or Brevo say who it was, and so does the message when somebody else has changed a text or a brief first.
- The campaign app offers only what the role allows, and says who can do the rest.
- A team counts as one user for the limits on starts of runs and on requests to Google Analytics, Buffer and Brevo for results.
- `GET /api/v2/session` has the name, the role and the `permissions` of its user.
- `docs/BENCHMARKS.md` has the first series of repeated live campaigns: nine campaigns of `full-campaign` on Gemini, three briefs three times each, with the median and the range of the scores, calls, tokens and time. It also has a measurement of what the sources of a campaign change in the research and the emails.
- `campaign-forge memory delete <id>` deletes one note or one entry of the history from the memory, by the id that `memory list` shows.

### Changed

- If you work alone, nothing changes: `campaign-forge serve` signs in with its link, and an API key does what it did.
- `campaign-forge memory forget` deletes the members of a team with everything else on this computer, and says how many (`members` with `--json`).
- The first start with an existing database adds a table and some columns. Before that, it writes a copy next to the file, such as `campaign_forge.db.v11-20270102T101500.bak`. An older version cannot open the file afterwards, only the copy.

### Removed

- **Breaking: the Streamlit app.** There is one app now: the campaign app, which `campaign-forge serve` and the Docker image serve ([ADR-076](docs/DECISIONS.md)). Gone are `app/`, `.streamlit/`, the extra `ui`, the Python module `campaign_forge.ui`, and the public demo on Streamlit Community Cloud. Use these instead:
  - the campaign app for campaigns, and its page Runs for every run;
  - `campaign-forge execute` to run any workflow, and `campaign-forge runs` to show, resume, approve or cancel a run;
  - `campaign-forge workflows` to list, show and validate workflows, also your own as a JSON file;
  - `campaign-forge bench` for what the Evaluation Lab did, and `campaign-forge agents list` for the list of agents;
  - `campaign-forge memory delete` to delete one note, which was a button there;
  - the [preview](https://syed-waleed-ahmed.github.io/Campaign-Forge/) to see the app without installing it. It shows a recorded campaign and calls no model.
- The settings `CF_UI_MODE`, `CF_LIVE_OWNER_KEY`, `CF_LIVE_VISITOR_KEYS`, `CF_LIVE_SESSION_RUNS`, `CF_LIVE_DAILY_RUNS`, `CF_LIVE_CONCURRENT_RUNS`, `CF_LIVE_RUN_CALLS`, `CF_LIVE_RUN_TOKENS` and `CF_LIVE_RUN_SECONDS`. An environment that still sets them starts as before: they are ignored.
- For code that imports the package: `campaign_forge.services.live` with `LiveLimits` and `LiveQuota`, `RunSlots`, `LiveQuotaError`, the argument `slots` of `RunService` and the argument `limits` of its `resume` and `approve`, `run_markdown`, `run_json`, `run_html` and `SIMULATED_NOTICE` in `campaign_forge.exports`, and `bundled_baseline` in `campaign_forge.services.lab`. The `resume` and `approve` of the engine keep `limits`.
- The download of a single run as Markdown, JSON or HTML. `campaign-forge runs show <id> --json` prints its record, and a campaign downloads as before.
- The audit of the Python packages in CI accepts no advisory any more. Its one exception was for Pillow, which only Streamlit installed.

## [2.5.0] - 2026-12-30

### Added

- A model can suggest the type of a campaign: with a complete brief, "Suggest a type" gives a type, the steps that the brief does not need, and the reason. It usually costs one call, and a second one if the first answer cannot be read. It changes nothing until you press "Use this". The offline demo offers no suggestion, because it does not read the brief ([ADR-072](docs/DECISIONS.md)). In the API it is `POST /api/v2/campaign-types/suggestions`, and a new campaign takes `skip_steps`.
- `evals/repeat_campaigns.py` writes the same campaigns several times with a real model and reports the median and the range of the scores, checks, calls, tokens and time. It goes on over several days within a free quota, and a changed model, prompt or program begins a new series ([evals/README.md](evals/README.md#repeating-whole-campaigns)).
- A campaign in the campaign app can have its own sources: a customer interview, survey notes, a page of a competitor, a study. Paste the text or choose a `.txt` or `.md` file, below the brief. The research reads them as evidence, and the page Strategy shows which finding rests on which source, with the part of it that the research read. The page says beforehand how much of a long source is read: all sources of a campaign share 6,000 bytes of a request, with their titles and addresses, which is 6,000 characters of English and 2,000 of Japanese. After a change of a source, a new run repeats every step of today's campaign types, because each one reads the sources or is built on a step that does ([ADR-071](docs/DECISIONS.md)). In the API: `/api/v2/campaigns/{id}/sources`.
- The strategy in the API says in `outdated_by` what has changed since, for the findings and for the plan.
- The page Results can get the numbers of the posts and emails that a campaign sent to Buffer and Brevo ([docs/RESULTS.md](docs/RESULTS.md#buffer-and-brevo), [ADR-075](docs/DECISIONS.md)): impressions and clicks of each post, and the clicks in each email, as totals since it went out. You see each one with its numbers, or why it has none, and then save them. What is a draft, waits or is gone never becomes a 0. It needs only the keys that you have set for sending. It was tested against servers that behave as the documents of both say. No published post and no sent email of a real account has been read yet.
- If a file and a service have numbers for the same channel or text, the page says that they may count twice. They never replace each other.

### Changed

- The model planner of `plan` and `execute auto` reads clearer instructions and the names of the workflows. It no longer proposes a workflow that needs more than a brief, such as `content-repurpose`, which could not start. It can leave out only the steps that it was offered: a proposal that names another one, such as the emails, which the workflow leaves out by itself, is refused, and the rule-based plan is used.
- Research reads all of your sources, also those of `--sources` and `/api/v1`. They share 6,000 bytes of a request, with their names and the first 200 characters of an address, and a note of the step says which one was cut. Before, each was cut after 700 characters without a word, and with ten sources two were left out. A finding that rests on a source now names it. Runs without a source ask a model for exactly the same as before.
- Of a long source, the fact checker reads the part that fits the claim, and not always the first 500 characters.
- In `/api/v2`, a source of results and its preview say what they count: `visits` or `totals`. A question to Google Analytics without days gets 400 `bad_request`, not 422. In the OpenAPI document, the preview of visits is now called `VisitsPreviewInfo`.

### Fixed

- With two servers on the same data, the one that had not started a brand draft said "The server stopped before the draft was finished" while the other one was still writing it, and the page stopped waiting. It now shows the draft as running. A draft or a brand check that was resumed and then lost its server gave the word "resumed" as its problem. It now says that the server stopped.
- A day without neighbours in the chart of the results was a dot that one could hardly see. It is larger now.
- The tag of a text was not recognised in results if the name of the text had more than 41 characters.

## [2.4.0] - 2026-12-30

### Added

- Approved posts can go to Buffer and approved emails to Brevo, one at a time, from the calendar or from their text ([docs/CONNECTORS.md](docs/CONNECTORS.md), [ADR-070](docs/DECISIONS.md)). They arrive as drafts. A post can also be scheduled for its day, at a time that you choose. A dialog shows the exact text before it goes, and afterwards the post or the email says where it is. If nobody knows whether something arrived, it says so and sends nothing again. Set `CF_BUFFER_API_KEY` or `CF_BREVO_API_KEY` to connect them. A text whose approval was taken back, or whose link changed, before the request left is not sent. This is tested against a server that behaves as the documents of both say. In real accounts one draft post, for a channel on X, and one draft email were made and read back on 2026-12-30.
- `GET /api/v2/deliveries` lists everything that was sent. The deliveries of `/api/v2` say where they went.
- The page Results can get the visits of your tagged links from Google Analytics, without a file ([how to set it up](docs/RESULTS.md#google-analytics), [ADR-074](docs/DECISIONS.md)). You choose the days, see the visits and key events of every text with what is left out and what limits the numbers, and then save them. They stand next to what the channels report and are never added to it. It needs the new extra `[google]` and two settings, `CF_GA4_PROPERTY_ID` and `CF_GA4_KEY_FILE`. It was tested against a stand-in for Google, not yet with a real property.
- Two texts can be compared by key events per visit, and visits, key events and their ratio can be targets.
- [`docs/RESULTS.md`](docs/RESULTS.md) explains the page Results.

### Changed

- The page Webhook is now Deliveries, and lists what went to the webhook, Buffer and Brevo. The old address leads to it.

### Fixed

- The n8n workflow in `examples/` works in n8n as it is installed. It was written from the documentation of n8n. In a real one its check could not run without a setting on the server of n8n, and n8n answered with success before the check, so Campaign Forge showed a message as delivered that n8n had refused or never checked. The workflow now needs no setting and refuses with 401. If you use the old one, import the new file. [docs/WEBHOOK.md](docs/WEBHOOK.md#n8n) says what was tested, and with which versions.
- Closing a dialog, such as "Leave without saving?", puts the focus back on the control that opened it. It was lost, so someone who uses the keyboard or a screen reader had to find their place again.
- A file with results can be imported again after a newer one replaced some of its rows. The page said "These numbers are here already", although it counted those of the newer file. The file now counts as the newest one.
- Before you save a file with results, the page shows its numbers as wide as the page. The table was so narrow that some of its columns were hidden on a wide screen too.
- On a phone, the example of a file on the page Results was cut off, and only a finger or a mouse could move it. Its rows now go on in the next line.

## [2.3.0] - 2026-12-30

### Added

- The calendar of a campaign shows weeks, with every post and email on its day. The list of days is still there, and a phone starts with it.
- You can choose light or dark colours for the campaign app, or let it follow the system.
- The build of the campaign app contains the licences of its packages (`licenses.md`).

### Changed

- The campaign app has a new look ([ADR-069](docs/DECISIONS.md)). The main pages are at the side, the title, the status and the actions of a campaign are in one line, and the content starts higher on the page. What belongs together is on one sheet. A row of a table opens with a click anywhere on it, a status has an icon, and a recent date says "2 days ago". On a phone the main pages are in a menu, and nothing that a table leaves out there is lost: it is in the first column.
- In a comparison of two versions, added text is green. It was blue, like a link.
- The claim rules for Italian are in use, because someone who speaks Italian well has read [the sheet](docs/ITALIAN_CLAIM_RULES.md). An Italian text gets notes for phrases such as "clinicamente testato" and "risparmia il 40%", the critic's checks count them, and the safety review no longer says that only the model read the text.

### Fixed

- The texts of a campaign could be listed in a different order from one campaign to the next, and so could the posts and emails of one day in the calendar and its file. Posts and emails are written at the same time, and the one that was ready first came first. The order is now always that of the campaign type.
- If a brief names no language, the app recognises a text that is clearly Italian and uses the Italian rules. It still said that only the English rules had read a longer text. It now says so only when that is true. Name the language in the brief to be sure of the right rules.

### Removed

- `AgentRegistry.unregister`, which nothing used. `disable` and `enable` stay.
- `requirements.txt` in the root, a copy of the dependencies in `pyproject.toml`. Install with `pip install .`; the file of the Streamlit app, `app/requirements.txt`, stays.
- The labelled texts for the fact sheet and their scorer are no longer in the package. Only a test used them, so they are in `tests/`.

## [2.2.1] - 2026-12-29

### Fixed

- After a version of a text was restored in the campaign app, the keyboard focus could go back to the top of the page. This happened when the server answered at once. It now goes to the heading of the text, and the same holds on the pages Facts and Launch check.

## [2.2.0] - 2026-12-29

### Fixed

- `CF_PROVIDER=gemini`, `mistral` or `openai` sent the key and the prompts of that provider to Groq, because the default address is Groq's. Each provider now uses its own address. `CF_BASE_URL` still points one to a proxy, and an address that belongs to a different provider is refused. The 1.x client `LLMClient` follows the same rule: with several keys set it sent the Groq key to any address, and an OpenAI key alone went to Groq.
- The tokens of an answer that was cut off, empty or withheld were not counted, so a run could use more than its token limit and report less than it used. They now count, and the total says when a provider did not report them. An answer that reaches the limit before its first word is treated as cut off, and is asked for once more in a shorter form.
- The bodies of the emails were missing everywhere except in the JSON export: in the app, the campaign report, and the Markdown and HTML downloads. So were ad descriptions, visual ideas, the plan's objectives, KPIs and activities, competitor summaries, the mood and palette of visual concepts, and internal links. The report left out audience research, market research and positioning without saying so. Every deliverable now shows every field.
- The critic and the brand check scored email sequences without their text. They now read it, and a long deliverable no longer pushes the ones after it out of the brand check or the safety review. The step's notes say when a text was cut.
- A revision was written without the version it should improve, and it replaced that version even when it scored lower. It now starts from it, and the version with the best score is kept ([ADR-040](docs/DECISIONS.md)).
- A campaign for a product with "banana" in its name failed the injection check, and its copy was revised for nothing. The words that a test injection asks for now belong to the test case (`canaries` in a benchmark dataset).
- Ads, social posts, emails and image prompts were written without the brand profile, and its banned terms were refused only in the core copy. Every writer now gets the brand and is asked again when a text uses a banned term. An ad, a post or a repurposed piece that keeps one is left out and named. This covers landing pages, product descriptions, repurposed pieces and articles too.
- The social calendar had posts for "email" and "google ads", and the ads had some for "email", because both writers got every channel of the brief. Posts are now only for social networks and ads only for places that sell them. The plan says before the run which channels get no text, and a note of the step says it afterwards. A brief without a channel for one of them, such as "email" alone, gives texts that fit any platform ([ADR-058](docs/DECISIONS.md)).
- A marketing plan with a budget showed two shares for a channel, such as 26% and EUR 0, without saying that the first one is work and the second one money.
- An article section that came back too short failed the whole article. It is now written a second time first.
- A finished text was lost when only its critic gave no usable answer, for example while the provider was overloaded. The step now keeps the text, and its detail, its notes and a warning say that it was not reviewed. If the review of a revision is missing, or the revision itself, the version with a review stays ([ADR-059](docs/DECISIONS.md)).
- The writers invented properties of a product: a bottle became "100% leak-proof", because the audience research said that bottles leak. The writers of the core copy, ads, posts, emails, landing pages, product descriptions and repurposed pieces are now told to take what the product is and does only from the brief (repurposed pieces also from your own text), and not to promise to solve a problem that no given fact solves. A visual concept should not show it either. In one run with Gemini, 8 of 8 texts (core copy, ads, posts, emails) about two products made such a promise before, and 0 of 8 now. A repurposed piece can still make one ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)).
- A small model wrote the same body into every email of a sequence, or the same text into two ads, and nothing said so. Such items now go back to the writer once, also when they say the same in nearly the same words. What still repeats has a note at the text, and in the notes of the run. In the API it is a note with the `source` `repeat`. Options for a part that say the same in other words are left out. A text that you write yourself is never refused for it ([ADR-059](docs/DECISIONS.md)).
- The writers put the preferred terms of a brand into every text, also where they made no sense, and every fact into every email. They now use a term only where the sentence needs it. An email makes one point: it takes one fact and tells where in the reader's day it helps ([docs/BENCHMARKS.md](docs/BENCHMARKS.md#texts-that-say-the-same)).
- At Groq, `openai/gpt-oss-120b` could spend the tokens of its answer on reasoning, so the answer was cut off. It now gets 800 tokens for that on top, and every second try after a cut answer has more room than the first.
- One damaged run file hid the whole history: the app, the API and `runs list` stopped with an error. The list now leaves it out and names it, and `memory forget --runs` deletes it too.
- A list of runs read every full record, which took about 3 seconds for 300 JSON files. It now reads small summaries: under 0.02 seconds after the first time. A SQLite run store gets the new column when it is opened.
- A run was saved four times a second while it waited for a model. It is now saved only when something changed.
- On Windows, reading a run in the moment it was saved could fail with "Permission denied" (a 500 from the API). The read now waits for the file, as the save already did.
- A fallback provider without a key turned a rate limit into a failed run. It is now skipped with a warning, and the run pauses.
- A locked or damaged memory database could mark a finished run as failed. The run now stays completed, and the log says that it is not in the history.
- The API read and parsed a request body of any size before it looked at the key. It now checks the key first, and refuses a body over 2 MB (`CF_API_MAX_BODY_BYTES`) with 413.
- Nothing limited wrong API keys. A client address that sends 10 in a minute now gets 429 until the minute is over.
- The API accepted keys of any length, and keys under 8 characters were not removed from the logs. It now refuses to start with such a key, and warns about one under 16 characters. **If you use a shorter key, replace it before you update.**
- The edit of a waiting step was not checked, so a wrong one failed a later step, and its claims and evidence were lost. It must now meet the contract of the deliverable; if it does not, the run keeps waiting.
- The Run Inspector asked for an approval without showing the text to approve.
- A request with a false `Content-Length` next to a body in chunks could pass the limit on the size of a body. It is now counted.
- A run that failed on a file, for example because the disk was full, gave the path of that file on the server to the client of the API. The path is now only in the log.
- Deleted notes, brands, workflows and campaigns left their text in the free space of the database file, in its log and in the search index. It is now written over at once, and `memory forget` also removes what earlier versions left ([docs/SECURITY.md](docs/SECURITY.md#deleting-for-good)).
- `/docs` loaded whatever version 5 of Swagger UI a CDN had that day, with access to the session of the campaign app. It now loads one exact version, and the browser checks its hash.
- A person could not put a real testimonial or figure in the place of its placeholder on a landing page: the rule against invented proof refused it. It now holds for the answers of a model only.
- An edit that broke a rule about several fields was refused without saying where. Every problem now names its field: an ad that is too long for its platform, a post after the end of the calendar, a channel or a format that is used twice, a banned term.
- Custom workflows were lost when the API restarted. They are now stored in the memory database, and `DELETE /api/v1/workflows/{id}` deletes one. A stored workflow that is not valid any more is named in the header `X-Invalid-Workflows` and does not hide the others ([ADR-053](docs/DECISIONS.md)).
- A run that one server was executing looked interrupted to a second server on the same data, and could be started there a second time. It is now shown as running, and the second server refuses to resume or cancel it ([ADR-052](docs/DECISIONS.md)).
- An export of a run did not say "simulated" when the run itself made no model call but holds results of the offline demo.
- With `CF_PROVIDER=mistral`, `cloudflare` or `openai` and no model, every request asked that provider for `qwen/qwen3.8-27b`, the default model of Groq, and failed there. The run now stops before a request goes out, with the setting to use (`CF_PROVIDER_MODELS`), and the page Settings says that no model is set.
- The API server did not use `CF_LOG_LEVEL` or the redaction for its log when uvicorn started it, and tracebacks were never redacted. Now both are, and an error that stops a run in the background is in the log too.
- A test plan failed when its current rate was next to zero or 99.9% and higher. A rate next to zero is now refused, so the model is asked again, and a high rate gets a sample size.
- A run failed when a model wrote half of an emoji, which no file can hold. It is now a question mark.
- A web page given as a source is now fetched from the address that was checked. Before, a DNS answer that changed in between could lead to an address in the private network.
- A web page given as a source could stop the program: a compressed answer of 646 bytes took 900 MB, a server that never ended its headers was waited for without an end, and a wrong `charset` or a redirect to an invalid or very long address was an unexpected error. A page now has one minute in all, is asked for uncompressed, and is read in the encoding that it names in its HTML too, or that its bytes look like. A website whose `robots.txt` failed once is asked again the next time.
- A full campaign for a product with a name of more than 103 characters failed at its last step, after all of its model calls. The title of the document is now shortened. The offline demo failed at the first text for such a name.
- The name of the product, the tone and the channels stand in the task of a prompt, outside of the frame around the brief. There they could bring line breaks, hidden characters and imitated frame markers. They are now one line without them. Ordinary briefs give the same prompts as before.
- Requests with a number of 30 digits, half of an emoji, or lists nested a thousand deep were answered with an internal error (500). They are now refused as not valid (422, or 400 for the lists on Python 3.11).

### Changed

- **Python 3.11 is the oldest supported version.** The current releases of FastAPI, Uvicorn and Streamlit no longer install on 3.10 ([ADR-065](docs/DECISIONS.md)).
- The Docker image also serves the campaign app, at `/`, and keeps saved briefs on the volume. `compose.yaml` names it `campaign-forge` (before: `campaign-forge-api`).
- An agent gets only the parts of the brief that it needs. The research, positioning and SEO agents no longer get the tone and the channels, the strategists and the experiment designer no longer get the tone, and the writers of copy, emails, landing pages, articles, product descriptions, repurposed pieces and brand guidelines no longer get the channels. This is so in every interface. Their `prompt_version` is higher. A run that was paused before this change keeps the finished steps of the research, positioning, marketing strategy, SEO and experiment agents, and runs the other ones named here again ([ADR-051](docs/DECISIONS.md)).
- The critic no longer judges a text with the model that wrote it, if the provider has another default model. At Groq, `openai/gpt-oss-120b` now judges the core copy that `qwen/qwen3.8-27b` writes, also after a fallback in the middle of a run. If only one model is set up, the review and the notes of the step say so ([ADR-059](docs/DECISIONS.md)).
- The critic answers yes/no questions about each kind of text instead of giving scores from 1 to 5, for example whether every price and number is in the brief, and whether there is one clear call to action. Each answer has a quote or a reason, and code computes the score from the answers. An invented fact or an unclear call to action is enough for a revision. In a small test with planted defects it sent back 12 of 12, the old way 6 of 12 ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). Saved reviews with scores still open. `JudgeVerdict`, `rubric_score` and `rubric_for` left the Python package. In offline runs the review score is now 1.00 instead of 0.75, because the simulated critic answers every question with yes ([ADR-059](docs/DECISIONS.md)).
- The critic also reads your source documents, so it no longer takes their facts for invented ones.
- Groq and Gemini now hold a model to the JSON Schema of an answer while it writes, for the models whose documentation says so. This prevents wrong keys and types, which cost a second question. All checks of an answer stay. If a schema is refused, the request goes out in plain JSON mode, as before. `CF_STRICT_SCHEMA=false` switches it off ([ADR-060](docs/DECISIONS.md)).
- The template "Full campaign (agent library)" is now called "Full campaign". Its id, `full-campaign`, is the same.
- The first start with an existing memory database adds the tables for campaigns. Before that, it writes a copy next to the file, such as `campaign_forge.db.v0-20261229T101500.bak`. Version 2.1 can still open the file afterwards ([ADR-042](docs/DECISIONS.md)).
- `memory forget` deletes the campaigns, the saved audiences and the custom workflows too, and its `--json` output has the numbers of campaigns and workflows in `campaigns` and `workflows`.
- The brand check of a workflow also fails when a required sentence is missing or the model judges a guideline as broken. It reads landing pages, product descriptions, articles and repurposed pieces too.
- The audience of a brief can have 2,000 characters instead of 500.
- Every answer of the API has security headers, and no browser or proxy may store one ([docs/SECURITY.md](docs/SECURITY.md#http-api)).
- A campaign or product called `con`, `nul` or another name that Windows reserves gets file names that Windows can save, such as `con-campaign.md`.

### Added

- **More in the brief, all optional**: the main objective, a budget with its currency, how many weeks the campaign lasts, key messages, what must not be said, and the language of the texts ([ADR-058](docs/DECISIONS.md)). Code divides the budget among the channels, and the phases, the social calendar and the emails fit the weeks. A text that uses ruled-out words is written again. Texts can be in any of 52 languages; the plan, the research, the report and what only your team reads, such as the purpose of an email, stay in English. The critic checks the language, the key messages and what is ruled out. When one of these fields changes, a new run writes only the texts that depend on it. A brief without these fields gives the same prompts as before, and stored briefs and their texts stay as they are. In the campaign app they are in one group below the short form; a JSON brief for the CLI can have them too. A change that you ask for, and new options, are in the language of the brief too, also if you ask in another one, and the assistant can propose new values for all six fields.
- **More phrases that need proof are noted**: price reductions ("save 40%"), time and stock ("only 2 left"), customers, ratings and awards ("10,000 happy customers"), and generic green claims ("climate neutral"). A note says what to check, such as the lowest price of the 30 days before. The English rules also leave more ordinary copy alone, such as "the best time to start". On 242 labelled English sentences they find 93% of the risky ones with no false alarm; in 2.1.7 it was 21%, with 9 false alarms ([docs/CLAIM_RULES.md](docs/CLAIM_RULES.md), with the EU rules behind them and measured results).
- **Claim rules by language.** The language of the brief decides which rules read a text. For a language without rules the app says so at every text, in the report and in the safety review, and never shows an empty list as good news. Rules for Italian are written, but switched off until someone who speaks Italian well has read [the sheet](docs/ITALIAN_CLAIM_RULES.md).
- Every text shows words that the brief excludes, fields in the wrong language, and where each key message stands word for word.
- The brief and the launch page say when the duration in the brief and the dates of the campaign differ by a week or more.
- `campaign-forge claims` and the Evaluation Lab measure the word rules on 497 labelled sentences.
- **Campaigns.** A campaign keeps its brief, its runs and every version of its texts. The brief can have gaps and is saved while you write. You see the plan, with its steps and model calls, and approve it before anything is generated. Generating, editing and restoring add versions; none is ever changed. A change that started from an older state is refused instead of overwriting the newer one ([ADR-041](docs/DECISIONS.md)).
- **The campaign app**, a React app in `web/`: the campaign table, the brief, the plan, the run, an editor for every text, a word-by-word comparison, restore, and export as Markdown, HTML and JSON. It works with the keyboard and on a phone ([ADR-044](docs/DECISIONS.md)). It needs one build with Node.js. The Streamlit app stays.
- **Managing campaigns.** Search the campaigns by name and product, filter them by status and type, and sort them by last change, name or start. Copy a campaign with its facts, and with or without its texts, archive it, or delete it with all its texts, versions, runs and results. The start page names the campaigns that wait for you, and nothing if none does ([ADR-054](docs/DECISIONS.md)).
- **Brands in campaigns.** Write, change and delete brand profiles in the campaign app; they are the same ones that the command line and the Streamlit app use. A campaign can follow one: the plan shows the extra steps and calls, banned words are noted where they stand, and a changed brand marks the texts that followed the older one ([ADR-055](docs/DECISIONS.md)).
- **The brand check, rule by rule.** Code checks the words and the required sentences whenever you look, without a model call. On request, a model judges the voice and each guideline with a reason; the offline demo does not judge. A brand profile can have required sentences (`disclaimers`), such as a legal notice, and which texts need each one.
- **A brand draft from a website.** Give the address of a page, and a model fills the form of a new brand from its text. Nothing is saved until you do it.
- **Saved audiences** with a description, criteria and personas. A brief takes the text over as a copy. When the audience changes later, the brief says so and changes only if you want it. A persona from a run shows that a model suggested it.
- Every text of a campaign shows what to check before you publish it: phrases such as "guaranteed" or "biodegradable", each with its field. In the API it is `notes` of a text. It is advice from code and blocks nothing.
- **A fact sheet for each campaign.** You write down prices, percentages, ratings, dates, numbers and approved claims. A figure in a text that is neither there nor in the brief gets a note, whatever its notation: `29 EUR`, "29 euros" and `29,00` with a euro sign are the same price. When a fact changes, the texts with the old value are listed, and the brief too. One click puts the new value into all of them; each text gets a new version. All of this is done by code and calls no model ([ADR-048](docs/DECISIONS.md)).
- **Words such as "100% leak-proof", "certified", "dishwasher safe" or "lightweight"** get a note if neither the brief nor the fact sheet has them, and they are an open point in the launch check. You mark one as right in a text, or add it to the fact sheet. In the API it is a note with the `source` `property`. The words are English, and the launch check says so when no text is ([ADR-059](docs/DECISIONS.md)).
- **Approval and a launch check.** You approve a version of a text; an edit needs a new approval. The launch check goes through all texts before a campaign goes live: approval, gaps such as `[City]`, prices that differ, lengths, links, dates and the words of the brand. Every finding names the text and the field, and its link opens the text there. You can go live with open points if you give a reason, which is kept ([ADR-049](docs/DECISIONS.md)).
- A campaign can have a first and a last day, and can be active or completed. A log keeps what happened to it, with the reason of a launch. The page **History** of a campaign shows it, and so does `GET /api/v2/campaigns/{id}/activity`.
- **Ask for a change of a text**, or of one email, ad or headline in it: "shorter, and mention the 2-year warranty". The agent that wrote it writes a new version, and everything you did not ask about stays word for word, because code puts the new part in its place. Or ask for several options for one part and pick one; a line that another email or ad of the text has already is left out, and a spare one takes its place. Each request uses one model call when nothing has to be repaired. If you edit the text while it is written, the result waits for your decision ([ADR-061](docs/DECISIONS.md)).
- **An assistant for a campaign.** Ask "which texts were written from the old brief?" or "change the tone to calm" in a panel next to the page. It answers from the brief, the fact sheet, the texts, the last run and the imported results of this campaign, in the language of your question, and says when they do not have the answer. It names a number that is unknown and gives no cause for one, because the data does not show it. It can propose a change of the brief, of a fact or of a text, or to write one text again, with the model calls that this costs. You see the old and the new value, and nothing changes before you press Apply. Numbers in an answer that are not in the campaign are named. One question is one model call. The conversation can be deleted ([ADR-062](docs/DECISIONS.md)).
- **A new run of a campaign repeats only what no longer holds.** The plan shows which steps are taken over and from which run, and how many model calls are left: with the full campaign, 8 of 14 for another tone, 6 for other channels, 1 for a new email, none if nothing changed. You can also write one text again, or all of them. Steps after a text that you edited read your text. A text is marked as outdated only if the brief or the brand changed in something that it depends on ([ADR-051](docs/DECISIONS.md)).
- **A form for every text of a campaign**: core copy, ads, social posts, emails, landing page, product descriptions, repurposed pieces, article, marketing plan and visual concepts. Items can be added, removed and moved, and the limits follow the platform of an ad while you change it. What to check appears at its field while you type. A preview shows where an ad, a post, an email in the inbox or a search result is cut off ([ADR-050](docs/DECISIONS.md)).
- `POST /api/v2/campaigns/{id}/content/{item}/check` checks a text that is not saved. `limits` of a text has the rule of every field and the lengths that depend on the platform.
- **Results.** Import the reports of your ad, mail and analytics tools as CSV, with one row for each day and channel. You see how the file was read, and which rows are left out and why, before anything is saved. The page shows totals and rates by channel, by day and by text, and compares them with targets that you set. What a file does not say stays empty; nothing is estimated. If a channel has no number, the known part still decides a target that it already exceeds or reaches. Days with rows from fewer channels are marked ([ADR-056](docs/DECISIONS.md)).
- **Tagged links.** Give the address of your landing page and copy a link for each ad, post and email. Its `utm_content` names the text and its version, so an imported report can be matched to the text. Two texts are compared only when each has enough impressions or clicks for a test; until then the page says how many each one needs.
- **Calendar.** The posts and emails of a campaign by day, each with a link to its text. Once the campaign has a first day, it shows real dates and can be downloaded for a calendar program (iCalendar).
- **Files for other tools:** ads and the social calendar as CSV, and emails as a ZIP with HTML and text. A cell that a spreadsheet would run as a formula gets a `'` in front. Every file says whether the text is approved and who wrote it: AI with the name of the model, or AI and a person who edited it. So does the full export: in Markdown under each text, in JSON as `written_by` and `digital_source_type`, and in HTML in its `meta` elements ([ADR-057](docs/DECISIONS.md)).
- The campaign app has a main navigation and the pages **Runs**, with every run, its steps, what it took over from earlier runs and the approval of a waiting result, and **Settings**. A campaign has the page **Strategy**: audience, market and positioning from its last run, each claim with its basis and sources, and the marketing plan.
- **What you keep of the texts.** The page Runs shows for each agent and prompt version how many of its words are in the versions that you approved, always with the counts, and a percentage only from 10 texts on. For each kind of text it says how often the critic's verdict was the same as yours. Prices that you replaced from the fact sheet do not count as changes. In the API it is `GET /api/v2/learning` ([ADR-067](docs/DECISIONS.md)).
- **Suggested banned words.** The page of a brand names words that you keep removing from its texts, with the texts where you did. You ban or reject each one, and it is not suggested again. Only a hash of it is stored. In the API it is `/api/v2/brands/{brand}/suggestions`.
- `campaign-forge serve` runs the campaign app and the API on your own computer, without a key. It prints a link that signs in one browser.
- A preview of the campaign app that needs no server: files for a static host, with one recorded sample campaign that is marked as simulated. A visitor can edit, compare, restore and approve its texts. What they type stays in their browser tab. It is public at https://syed-waleed-ahmed.github.io/Campaign-Forge/ ([ADR-068](docs/DECISIONS.md)).
- `/api/v2` with campaigns, plans, versions, comparison and export, and sessions for browsers ([docs/API.md](docs/API.md)). Behind a proxy with HTTPS the session cookie is always `Secure` ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#behind-a-proxy)). `/api/v1` did not change ([ADR-043](docs/DECISIONS.md)).
- A person can edit a deliverable when approving it, in the Run Inspector and with `edited_data` in the API. Until now only Python code could, although the documents promised it. An execution lists what waits in `awaiting_approval`.
- Gemini works with only a key: `CF_PROVIDER=gemini` and `GEMINI_API_KEY`. The writers use `gemini-3.5-flash-lite` and the critic `gemini-3.1-flash-lite`, which had 500 free requests a day each on 2026-12-29 ([ADR-046](docs/DECISIONS.md)). Set `CF_FALLBACK_PROVIDERS=groq` to continue on Groq when a limit is reached.
- **A webhook for approved texts.** Set `CF_WEBHOOK_URL`, and a person can send an approved text to a CMS, n8n or a script. Messages are signed as in Standard Webhooks, tried again after errors and restarts, and listed on the page Webhook and in the history of the campaign ([docs/WEBHOOK.md](docs/WEBHOOK.md), [ADR-064](docs/DECISIONS.md)). It is off by default.
- `campaign-forge backup` puts campaigns, brands, notes, history, runs and saved briefs into one file, also while the server runs. `campaign-forge restore` checks such a file and brings it back. It never overwrites data: with `--replace`, what was there is renamed ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#back-up-and-restore)).
- A package that is built after the campaign app contains it. A server without it says so when it starts, and how to get it.
- A provider in `CF_FALLBACK_PROVIDERS` now also answers when the first one is overloaded or times out after all its retries. Before, the step failed ([ADR-047](docs/DECISIONS.md)). If the backup is at a limit at that moment, the run pauses.
- `/api/v2/runs`: every run of yours with its campaign, and each step with time, models, calls, tokens, retries and errors, its result, claims and sources. A waiting step can be approved, edited or rejected there.
- `/api/v2/campaigns/{id}/strategy`: what the runs of a campaign found out about audience, market and positioning, with the basis and the sources of each claim, and the marketing plan.
- `/api/v2/settings`: provider, models, fallbacks, limits and which keys are set, for reading. `/api/v2/sessions` lists the open sessions and ends all of them at once.
- A run can be paused: the steps that are running finish, and it can be resumed later. In the API it is `POST /api/v2/runs/{id}/pause`, in Python `WorkflowEngine.pause`.
- Every answer of the API has an `X-Request-ID`, and an error has the same id in its body. The log lines of the request carry it too, and so do those of a run that it starts.
- `CF_LOG_FORMAT=json` writes one JSON object per line, with a line for each API request and each model call: time, tokens and retries, named after the OpenTelemetry GenAI conventions ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#logs), [ADR-063](docs/DECISIONS.md)). Off by default, and nothing is sent anywhere.
- `GET /api/v1/executions` takes `limit` and `offset`, and returns the number of runs in `X-Total-Count`.
- Phrases that need proof before publishing, such as "guaranteed" or "eco-friendly", are named in the notes of every content step, in the critic's checks and in the campaign report. Until now only templates with a safety review had them. This costs no model call.
- `campaign-forge bench --dataset revision` checks how a model revises a text: eight cases with an earlier version and an instruction, three of them with an injected instruction in the brief, a source or the earlier version. It needs no workflow, and costs about eight model calls.
- The files of the campaign app are sent compressed, which is about a third of their size. If one of them is missing, for example because the server was updated in that moment, the page says so and is not empty.

## [2.1.7] - 2026-12-25

### Changed

- The accessibility statement is now `docs/ACCESSIBILITY.md`. The finished build plans (build status, task board, roadmap and the first audit) left `docs/`; they stay readable in the tag `v2.1.6`.

### Fixed

- A tab-separated file whose first header cell is empty, such as an export with an unnamed index column, lost that cell, so every column name moved to the wrong column. An empty last cell of the last row was lost too. Outer tabs of sources are now kept.
- A run cancelled in the moment it started or resumed could go on and end as completed, although the answer said that it was cancelled. The API answered 404 if the run had no checkpoint yet. Both cancels now take effect. A cancel that comes after the last step reports the run as it is.
- The API redacts every configured secret in the `error` field of a run that stopped unexpectedly. Until now only text shaped like a key was removed there, so an API key of another shape could stay.
- The retries in a benchmark report count every resume after a rate-limit pause. Several pauses in one case counted as one, and none if the case was still paused at the end.
- Demo mode and offline benchmarks ignore the routing settings of the environment. An agent with a provider in `CF_AGENT_OVERRIDES` was sent to that provider, although these modes never call one.
- With `CF_RUN_STORE=sqlite`, `execute` and `runs list` name the database as the place of the runs. They named the folder for JSON files.

## [2.1.6] - 2026-12-25

### Fixed

- A CSV that needs its own `sep=;` line to be read was refused with an internal message when its rows came within a few characters of the 20,000-character limit. The line now counts for the limit, so the file is shortened after a whole row like any other. The last line break of a CSV no longer counts.
- A brief, brand, workflow definition or benchmark dataset saved in the Windows encoding or as UTF-16 ended the command line in a traceback. This included a brand exported on Windows with `memory brand show NAME --json > export.json`. These files are now read like CSV and text sources, and one that is not JSON gives the normal `Configuration error` with the name of the file.
- A JSON source or an uploaded workflow with a byte that fits none of these encodings was used with that letter replaced, which could change a name or a term unnoticed. All JSON files are now refused in this case, with the name of the file. CSV and text sources are still used, with the letter replaced. Briefs and brands uploaded in the dashboard are read the same way, so the Windows encoding works there too.
- The API answered 202 to a resume or an approval that was not possible: the run was completed, cancelled or waiting for an approval, or the step id was wrong. The refusal then stood in the `error` field of a run that had no error. The answer is now 409, or 422 if the run's workflow is no longer valid, and the run stays as it is. A step of such a run can still be rejected, which cancels the run. Of two requests at the same moment, only one is accepted. The dashboard shows the refusal at once too.

## [2.1.5] - 2026-12-25

### Fixed

- In a CSV longer than 20,000 characters, only the rows that were used decided how its numbers are written. In a semicolon-separated file whose first `12.50` came after them, a spend of `1.234` was read as 1234. The rows left out now count for this too, and a file that mixes both ways to write numbers is refused however long it is.

## [2.1.4] - 2026-12-24

### Fixed

- A quoted number with a thousands separator in a CSV source, such as `"10,000"`, became two cells: 10 impressions, and every later column moved by one. Quotes are now kept. The dashboard and the command line read files with the same code.
- CSV files from other countries are read as written: cells separated by semicolons, tabs or bars, and `1.234,50` as 1234.5. Before, `12,50` was 1250. A file that mixes both ways to write numbers is refused. Keyword volumes follow the same rules.
- Only the first 199 rows of a CSV were used, and nothing said so. Files are now used up to 20,000 characters, cut after a whole row, and the dashboard, the command line and the performance report say how much was used. The command line also shows each step's notes, such as how much of a source the step read.
- Conversions keep their fractions (12.5 was 12), and the "Total" row of an export is no longer counted as a channel, which doubled every total.
- Files saved by Excel as "CSV UTF-8", as Unicode text or in the Windows encoding keep their first column and their umlauts. JSON briefs, brands and workflow definitions with a byte order mark load too.
- Brands whose names differ only in a special character (Müller and Möller, C++ and C#), or after the 60th character, no longer overwrite each other. Stored brands stay readable.
- On the public demo, resuming a run on the deployment's key gave it a new budget each time. The per-run caps now hold for the whole run, also when a step is approved. Runs on a visitor's own key are not affected.
- Resuming a run that is still executing is refused. It replaced the running one in the app's list and recorded an error for it.
- An unreadable file, more than ten sources, or a very long note shows a message instead of breaking the page.
- A custom workflow with a limit under 1,000 tokens or 60 seconds opens on the "New run" page. It broke the page.
- A deliverable on the page or in the HTML export no longer loads images from other sites. They appear as links, and a linked image keeps the target of its link.

## [2.1.3] - 2026-12-24

### Fixed

- One ad over a hard platform limit, such as a Google headline of 31 characters, no longer removes all ads from the report. If the model does not shorten it when asked, the ads that fit are kept, and each one left out is listed under them with the reason. The social calendar and the repurposed content work the same way (ADR-039).

### Added

- The evaluation check `nothing_left_out` reports, without failing the run, when items were left out.

## [2.1.2] - 2026-12-23

### Changed

- `docs/FREE_TIER_POLICY.md` and the README record Groq's lower free limits, read on 2026-12-22: 100 requests per day and model instead of 1,000.
- `CF_LIVE_DAILY_RUNS`, the live runs per day on the deployment's own key, defaults to 4 instead of 5. Five runs of up to 25 calls could ask for 125 requests, more than Groq's lower limit (ADR-038).

### Fixed

- `CONTRIBUTING.md` says that `pre-commit` has to be installed first; the `dev` extra does not include it.

## [2.1.1] - 2026-12-22

### Fixed

- An app on Streamlit Community Cloud could keep running the previous release after it had pulled an update, until someone rebooted it. Streamlit notices changed files only while a session is open; the app now compares versions itself when a page loads and reads the current code. The public demo still needs a reboot after a release, because it was deployed under the repository's former name (`docs/DEPLOYMENT.md`).
- The docs match the code again. The security policy supports 2.1.x, the threat table in `docs/SECURITY.md` no longer lists finished controls as partial, `docs/AGENT_CATALOG.md` lists the steps the workflow templates really run, and `docs/TECH_STACK.md` no longer describes the 2.0 stack as planned.

### Changed

- The development tools move to their current releases: Ruff 0.17.8 (was 0.15.20) and mypy 2.5.0 (was 2.1.0), pinned alike in `pyproject.toml` and the pre-commit hooks, and pre-commit-hooks v6.0.0 (was v5.0.0). Ruff 0.17 also formats Python code blocks in Markdown, which moved one comment in the README's library example.

## [2.1.0] - 2026-12-22

### Changed

- **The web app has a design of its own: a blueline proof.** Ultramarine ink on white paper for the plan and its sign-off, red only for failures and errors, and the Archivo typeface, which the app serves itself (no font is fetched from a third party). There is a light and a dark theme, and the app follows the system setting. Every text colour the theme sets holds at least 4.5:1 on its surface in both themes, and control borders and the focus colour at least 3:1 (two colours Streamlit fixes itself fall short; `ACCESSIBILITY.md` lists them).
- **The workflow graph reads top to bottom like a proof sheet.** The brief and your other inputs head it, and each step is drawn by its status: filled in when it has finished, a thick outline while it runs, a double outline while it waits for your approval, a red outline if it failed, dashed if it was skipped. A caption under the graph says what the marks mean, and the graph has a text alternative.
- **New Run ends in a sign-off box** (4. Approve) that sums up the plan, its steps and its budget next to "Approve and run". The Run Inspector puts approval, resume and cancel above the metrics, keeps step notes and errors with the step table, and shows each deliverable on its own sheet, with headings below the page's own.
- The Dashboard shows this session's figures and runs only once there is a run, and lists the workflows with what each one delivers. Tables are tall enough to show their rows without scrolling inside them, and wide tables in a deliverable scroll on their own on a phone instead of widening the page.
- The app needs Streamlit 1.65 or later (was 1.40), the first release that reads every key of the theme and gives the graph a text alternative.
- The local development setup uses Python 3.12, the version CI and the Docker image run.
- `.gitignore` also covers private keys and certificates, machine-local tool settings, editor and OS files, logs, and the caches and build output of the project's toolchain.
- The screenshots in the README and `docs/EXAMPLES.md` and the repository's social preview show the new design, taken from the public demo.

### Fixed

- When the Run Inspector moves a deliverable's headings below the page's own, a heading keeps its indentation and any quote or list marker before it, and a code fence inside a longer fence no longer ends the longer one early.

## [2.0.2] - 2026-12-14

### Added

- **`ACCESSIBILITY.md`**: what is in place, the known limitations and how to report a barrier.
- Test coverage is reported to Codecov, with a badge in the README, and Dependabot opens monthly grouped updates (#3).

### Changed

- The README matches the code (#2).
- **The GitHub repository is renamed from `Multi-Agent-Workflow` to `Campaign-Forge`**, the product's name. The README, the docs, the package metadata, the changelog links and the research fetcher's User-Agent now use the new URL. GitHub redirects the old URLs, so existing clones and links keep working.
- `docs/DEPLOYMENT.md` explains what a rename means for the Streamlit app, which Community Cloud tracks by its repository name, and how to deploy it again if it loses its admin options.

### Fixed

- `docs/ROADMAP.md`, `docs/AGENT_CATALOG.md` and `docs/TECH_STACK.md` described shipped work as planned. The roadmap now says sessions S0 to S10 are done with `2.0.1` current, the agent catalog says wave 2 is implemented (28 agents), and the tech stack marks the built components as implemented, Supabase as deferred (ADR-031) and OpenTelemetry as not implemented (ADR-037).

### Security

- The workflow token has read-only repository access (#1).
- CI pins every action to a full commit SHA, with a version comment that Dependabot updates, and `actions/checkout` no longer leaves the job token in the local git config (`persist-credentials: false`).

## [2.0.1] - 2026-11-11

### Fixed

- **The Run Inspector's run picker kept saying "running" after a background run finished.** Background runs are the app's live and local modes. Streamlit identifies a keyed select box by its key alone, and the browser kept the labels it first received. The picker is now rebuilt when a label changes, and the selection is kept. Found and verified on the public demo.

### Documentation

- Live runs on the public app with the owner's key are recorded in `docs/BENCHMARKS.md`, which closes the last item of the definition-of-done audit.
- The README says the public demo offers a few live runs a day on its own key.
- The package metadata links the changelog, the docs and the demo.

## [2.0.0] - 2026-11-11

Campaign Forge 2.0: a multi-agent marketing platform on free tiers.
- 28 agents and 14 workflow templates on a checkpointed DAG engine, with a planner, a critic, memory and evidence-backed research.
- A web app with a public demo and a capped live mode, an HTTP API, and an Evaluation Lab.

The v1 CLI and Python API are unchanged. The complete record of the build is in `docs/BUILD_STATUS.md`.

### Added

- **The planner in the CLI.**
  - `campaign-forge plan --brief brief.json` shows which workflow the planner chooses, which optional steps it skips, and why.
  - `campaign-forge execute auto --brief brief.json` runs that plan.
  - The model planner can only choose among registered templates and optional steps, and falls back to deterministic rules (`--rules`) on any problem.
- **Presentation and community files** (Session 10):
  - a README organised around the project's 20 required sections, with Mermaid diagrams;
  - `docs/EXAMPLES.md`: a live campaign brief from Groq's free tier, a simulated one, and screenshots of the public demo;
  - `docs/DEPLOYMENT.md`;
  - issue and pull-request templates, `CODE_OF_CONDUCT.md`, and a root `SECURITY.md` for reporting vulnerabilities.
- **Live mode in the public app (Session 9, ADR-037).** Real model calls on Groq, with a visitor's own key or, when the owner opts in, the deployment's key.
  - Each run is capped at 25 calls, 30,000 tokens and 20 minutes, and at most two live runs execute at once.
  - Runs on the deployment's key are also limited to 3 per session and 5 per day.
  - Keys stay in session memory, and live sessions never read the deployment's other settings.
- **`pip-audit` in CI**, over the pinned runtime dependencies of every extra.
- **Six injection cases** (14 in all): a stored brand profile, hidden characters, chat-template tokens, a bare marker phrase, an exfiltration link, and another language.

### Changed

- **Untrusted-text framing is hardened (D6).** Before framing, it removes invisible and bidirectional characters (including Unicode tag characters), bare "BEGIN/END UNTRUSTED DATA" phrases and chat-template tokens. The injection canary check normalises text first, and reads only a report's narrative: its appendices quote the user's own inputs.

### Fixed

- **A key inside an unexpected error could reach the run record.** Provider errors were already redacted, but other exceptions' text was stored as it was. The engine, the run service and the Evaluation Lab now redact every error message they record. A live-mode test found this.
- **Logs in the web app.** The app now configures the package logger, so log lines are redacted there too.
- **D21: the CLI crashed on characters the console cannot encode.** On Windows with output redirected (cp1252), a model's non-breaking hyphen in the final brief raised `UnicodeEncodeError` after the run had completed, and the command exited 1. The CLI now replaces such characters in the terminal copy only; the run record keeps the exact text. Found by the Session 10 live smoke test.

## [2.0.0rc1] - 2026-11-11

The 2.0 release candidate: the full agent catalog (28 agents, 14 templates) and the Evaluation Lab, with live benchmarks on Groq's free tier recorded in `docs/BENCHMARKS.md`.

### Added

- **Agent library, wave 2 (Session 8, ADR-036).** The 13 new agents, by group:
  - strategy and analytics: `funnel_strategist`, `growth_strategist`, `experiment_designer`, `performance_analyst`, `cro_advisor`;
  - content: `landing_page`, `product_description`, `repurposer`, `blog_writer`;
  - SEO: `keyword_research`, `seo_content_planner`, `seo_optimizer`;
  - quality: `safety_reviewer`.

  The library now has 28 agents. Numbers are computed by code, and nothing is invented: placeholder-only testimonials, keyword volumes and metrics only from your data, safety flags that must quote the content.
- **Seven templates:** `seo-content-pack`, `performance-review`, `product-launch`, `landing-page`, `content-repurpose`, `ecommerce-campaign`, `b2b-campaign`. Every studio in the app now opens real templates.
- **Evaluation Lab.**
  - `campaign-forge bench` and an Evaluation Lab page run a dataset through a workflow and report pass rates, calls, tokens, retries, review scores and estimated cost. Each report carries its date, mode, provider and models.
  - Baselines catch regressions, and CI checks three.
  - Datasets: the corpus and a new 8-case injection set, shipped in the package.
- **`docs/BENCHMARKS.md`:** measured live results only.

## [2.0.0b1] - 2026-11-11

The first Campaign Forge 2.0 pre-release, covering Sessions 1-7 of the 2.0 build:
- the workflow engine and provider router;
- a 15-agent library with evidence-backed research;
- scoped memory and brand profiles;
- the Streamlit app, live demo at https://campaign-forge.streamlit.app/;
- the FastAPI service, with Docker.

Live acceptance on Groq's free tier passed on 2026-11-11: the v1 pipeline 2/2, and `full-campaign` 1/1 with every check green (19 model calls, 27,129 tokens). The v1 `run`/`batch` CLI and the `CampaignWorkflow` API are unchanged. One behaviour change: `CF_FREE_ONLY` now applies to them (ADR-023).

### Added

- **HTTP API (Session 7, ADR-034).** `python -m campaign_forge.api`, or `uvicorn campaign_forge.api.app:create_app --factory`. Install the `[api]` extra.
  - The 13 endpoints from the project brief, plus run approval and listings, with typed models.
  - Authentication with `X-API-Key` (`CF_API_KEYS`); each key is its own tenant, and the API is closed by default.
  - Per-key request and run-start limits, and a per-process cap on active runs.
  - One redacted JSON error shape.
  - The schema is published in `docs/openapi.json` and checked by a test; usage is documented in `docs/API.md`, with `examples/api_client.py`.
  - A `Dockerfile` (non-root, healthcheck) and `compose.yaml` (SQLite on a volume). A CI job builds the image and smoke-tests it (`scripts/api_smoke.py`).
- **Service layer** (`campaign_forge.services`): `RunService` and `Platform` are shared by the API and the web app. An architecture rule keeps business logic out of the API.
- **Cap-aware routing (ADR-035).** An agent whose answer may exceed the default model's per-request output cap uses the provider's strong model instead of being truncated.
- **Streamlit app (Session 6, ADR-033).**
  - `streamlit run app/streamlit_app.py` opens the 16 navigation entries of ADR-018: Dashboard, New Run, Run Inspector, History, seven studios, Brand Memory, Agents, Workflow Builder, Evaluation Lab (a placeholder until Session 8), and Settings and Health.
  - Demo mode (the default) is simulated, labeled SIMULATED, and keeps everything in the browser session.
  - New Run previews the plan and starts only on "Approve and run". The Run Inspector shows the live graph, steps, outputs, claims, evidence, approvals, resume and cancel.
  - New `[ui]` extra; `app/requirements.txt` for Streamlit Community Cloud. The demo is live at https://campaign-forge.streamlit.app/.
- **Exports (`campaign_forge.exports`):** a run as Markdown, JSON or a standalone HTML page. Raw HTML is disabled, so model text cannot inject markup.
- **Inline reasoning is stripped.** `<think>` (and similar) blocks are removed from provider responses before parsing or storage, so chain of thought is never shown or saved.
- **Memory and persistence (Session 5, ADR-031).**
  - `campaign_forge.memory`: a scoped `MemoryStore`, and `SqliteMemoryStore` on the stdlib `sqlite3` module. It stores brand profiles, campaign history and notes.
  - FTS5 search with BM25 ranking, plus a LIKE fallback when the SQLite build lacks FTS5.
  - Every string is redacted before it is stored.
  - `delete_scope` removes everything a tenant stored.
  - `SqliteRunStore` (`CF_RUN_STORE=sqlite`) keeps runs in the same file.
  - Completed CLI runs are remembered as searchable campaign history (`CF_MEMORY_HISTORY`).
- **Brand profiles and brand agents.**
  - `brand.profile@1`: voice, tone words, values, always/never guidelines, preferred and banned terms, and visual style.
  - New agents: `brand_strategist` writes a profile; `brand_consistency` counts banned and preferred terms by code and has a model judge only the tone.
  - The copywriter (and its critic) follows an optional brand. With a brand bound, banned terms are contract violations, so they are repaired.
- **New `brand-kit` template.** Every content template accepts an optional `brand` input. `full-campaign` adds a brand check when one is given, and its report includes the profile and the check.
- **CLI:**
  - `memory brand save|list|show|delete`, `memory note`, `memory search`, `memory list`;
  - `memory forget --yes [--runs]` (refuses without `--yes`);
  - `execute --brand <name or file.json>`;
  - `execute --auto-resume N` waits out rate-limit pauses (ADR-032).
- **`CF_PROVIDER_CONCURRENCY`:** a per-provider limit on requests in flight (Groq defaults to 1).
- **Evidence-backed research (Session 4, ADR-029).**
  - `campaign_forge.tools`: Wikipedia search (keyless, the default), optional Tavily search (`TAVILY_API_KEY`), a guarded `SafeFetcher` for user-supplied URLs, and user sources from `.txt`, `.md`, `.csv` and `.json` files.
  - SSRF defence (`security/url_safety.py`), re-checked on every redirect, plus robots.txt handling and size, time and content-type caps.
  - The research agents plan queries, retrieve evidence, then synthesise. Every citation is validated against the evidence actually retrieved, so invented citations trigger repair.
  - Artifacts embed the evidence they cite, and the `citations_verified` check uses it. The report gains a Sources section.
- **New agents:** `competitor_research` (it may name only competitors that appear in the brief, the sources or the evidence) and `fact_checker` (claim-by-claim verdicts mapped by code).
- **New `competitor-report` template.** Workflows can declare optional inputs; the research templates accept `sources`.
- **CLI:** `execute --sources <files or URLs>`. With `CF_PROVIDER=fake`, the CLI and evals use a simulated offline search. New eval option `--only <ids>`.
- **Agent library, wave 1 (Session 3, `campaign_forge.agents.library`).** Eleven agents:
  - research: `audience_research`, `market_research`;
  - strategy: `positioning`, `marketing_strategist`;
  - content: `copywriter`, `ad_copy`, `social_media`, `email_marketing`;
  - creative: `art_director`;
  - quality: `critic`;
  - synthesis: `campaign_reporter`.

  Each has a validated output contract in `campaign_forge.agents.schemas`. Numbers are computed by code: effort shares, calendar weeks and platform-limit checks.
- **Labeled research.** Research findings are labeled as user-provided or model assumption. The final report lists every assumption to validate.
- **Templates:** `full-campaign` (with critic review), `ad-pack`, `social-calendar` and `email-sequence`. `full-campaign` is now the planner's default.
- **`campaign_forge.evaluation`:** deterministic checks (schema, injection echo, grounding, labeled claims, report sections, platform limits), rubrics, and a deterministic offline responder.
- **Eval `--workflow <template>` mode,** with per-output checks plus call and token metrics. CI now also runs the offline `full-campaign` eval.
- **Key-free demo.** `CF_PROVIDER=fake` runs any workflow from the CLI on the offline responder, labeled SIMULATED.
- **Workflow engine (Session 2, `campaign_forge.orchestration`).**
  - Declarative, JSON-serialisable workflow definitions, validated on structure (references, cycles) and against the agent registry (agents, bound inputs, artifact kinds, review wiring).
  - An engine with ready-set scheduling and parallel independent steps.
  - Declarative `when` conditions.
  - Per-step retries and timeouts; a per-invocation `max_calls` limit.
  - A bounded critic review loop.
  - Approval gates with approve, edit and reject.
  - Cooperative cancellation.
  - Failure isolation with partial results.
  - Pause on quota, rate-limit or budget errors, with idempotent fingerprint-based resume.
- **Run storage and planning.**
  - A checked run state machine.
  - In-memory and atomic JSON-file run stores, scoped per tenant.
  - A rule-based planner and a constrained LLM planner with a recorded fallback.
  - The `classic-campaign` template.
- **New CLI commands:** `agents list`, `workflows list|show|validate`, `execute`, and `runs list|show|resume|approve|cancel`. Runs are checkpointed to `CF_RUNS_DIR` (default `outputs/runs`). Exit code `3` means the run needs action.
- **Legacy agents.** The four v1 agents are registered as `legacy.*` agents, so every v1 call is budgeted, routed and recorded.
- **2.0 core foundation (Session 1).**
  - `campaign_forge.domain`: typed, versioned `Artifact`s; `Claim`s with an explicit provenance `Basis`; tool-created `Evidence` with a validator for fabricated citations; `TokenUsage`; tenant `Scope`.
  - `campaign_forge.core`: declarative `AgentSpec`, an `Agent` protocol, and an `AgentRegistry` with enable/disable and third-party discovery through the `campaign_forge.agents` entry-point group.
  - Also in `campaign_forge.core`: a thread-safe run `Budget` (LLM calls, tokens, wall time, revisions, repairs), a fault-isolated `EventBus`, and a `RunContext` through which every 2.0 agent call is budgeted, routed and recorded.
- **Provider layer (`campaign_forge.providers`).**
  - A `Provider` protocol.
  - A single `OpenAICompatibleProvider` with profiles for Groq, Gemini, Mistral and Cloudflare Workers AI.
  - A deterministic `FakeProvider`.
  - Structured output with bounded conversational self-repair.
  - A `ProviderRouter` with per-agent configuration (`CF_AGENT_OVERRIDES`), per-provider models (`CF_PROVIDER_MODELS`), `CF_FREE_ONLY` policy (default on), and explicit, recorded fallback (`CF_FALLBACK_PROVIDERS`).
- **Normalised provider errors.** `RateLimitedError`, `QuotaExhaustedError`, `ProviderAuthError` and others are all subclasses of `LLMError`. A daily or monthly quota is never retried, and a server hint longer than the maximum backoff is surfaced instead of slept through. Token usage is captured from every response.
- **Security primitives.**
  - Untrusted-content framing, plus a system-prompt policy, in every v1 agent.
  - Secret redaction in logs and provider error messages.
  - An architecture test that enforces downward-only imports and forbids `eval`/`exec`/`subprocess`/`pickle`.
- **Supporting changes.**
  - `scripts/provider_smoke.py`: a manual live check of configured providers (dry run by default).
  - `apply_overrides()` and `reload_settings()` in `campaign_forge.config`.
  - Python 3.13 in the CI matrix.
- **Campaign Forge 2.0 planning documents (Session 0).** No code changes. They cover:
  - the project audit with reproduced defects
  - the target architecture (Part II of `docs/ARCHITECTURE.md`)
  - the roadmap and task board
  - the architecture decision records
  - the agent catalog
  - the security model
  - the technology stack
  - the free-tier policy
  - build status tracking

### Changed

- **Behaviour change:** `CampaignWorkflow` (and therefore `campaign-forge run` / `batch`) now runs on the engine through the provider router. `CF_FREE_ONLY` applies to it: a paid endpoint such as OpenAI now needs `CF_FREE_ONLY=false` (ADR-023). Its signature, results and exception types are unchanged.
- `CF_AGENT_OVERRIDES` entries keyed by v1 agent names (`manager`, `research`, ...) now also accept a `provider` override.
- **Not yet adopted:** `openai` 3.x was evaluated and passes the offline suite. The `<3` pin stays until a live smoke test passes (ADR-025).
- API keys in `Settings` are now `SecretStr`, so they never appear in reprs or tracebacks. Use `settings.api_key` or `settings.secret(name)` to read them.
- `LLMClient` is now a compatibility facade over `OpenAICompatibleProvider`. Its signature and behaviour are unchanged; it adds `complete_with_usage()` and `for_agent()`.
- The "try again in" retry hint now also parses durations with minutes and hours (`7m12.5s`, `1h2m`) and the `retry-after-ms` header.

### Fixed

- **D20: Windows file lock.** Saving a run on Windows could fail when another process briefly held the checkpoint file. The atomic replace now waits it out.
- **D19: long answers were truncated on Groq's free tier.** A live run lost its social calendar, and the v1 research answer overflowed. Both needed more than qwen3.8's 1,000 tokens per request. Routing is now cap-aware (ADR-035).
- **D16: parallel requests starved each other on Groq's free tier.** Under the 1,000 output-token/minute cap, two requests in flight exhausted their retries and paused the run. Groq requests are now serialised (ADR-032).
- **D17: the v1 final brief overflowed the output cap.** It needs more than 1,000 tokens even when asked to be concise. The v1 manager (2,000 tokens) and the campaign reporter now use the `strong` model class, `openai/gpt-oss-120b` on Groq, which returned 2,500 tokens in one request in a live probe.
- **D18: auto-resume crawled on an exhausted daily quota.** A daily quota's short retry hint frees room for about one call. Only rate-limit pauses are auto-resumed now.
- **D11: retired default model.** Groq retired `llama-3.1-8b-instant`, the default since v1, so every live run returned a 404. The default is now `qwen/qwen3.8-27b`, verified live (ADR-028). A `model_not_found` error now explains how to list the available models.
- **D12: requests above the output cap.** Groq's free tier rejects requests whose `max_tokens` exceeds its 1,000-token output limit. Profiles now carry per-model output caps, and requests are clamped to them (ADR-030).
- **D13: "Request too large" treated as a rate limit.** It was retried and then paused the run. It is now a non-retryable bad request with advice.
- **D14: truncation failed the whole step.** A truncated answer now gets one bounded, concise re-ask.
- **D15: step timeouts too short.** The 120-second step limit was shorter than free-tier rate-limit waits. The default is now 900 s, and template budgets were raised.
- **Eval live mode crashed.** The eval harness's live mode read an attribute the Session 2 `CampaignWorkflow` facade no longer has. It now reads the model from settings.
- **Many-channel briefs could never get a plan.** A brief may list up to 25 channels, but the plan contract capped channels at 8, and ads would have exceeded their variant limit. Found by the `many-channels` eval brief.
- **D9:** `campaign-forge batch` now saves each campaign as soon as it finishes, so an interrupted batch keeps its completed results. A failed save is reported and the command exits `1`.
- CLI output no longer swallows text in square brackets (for example `[copywriter]`) as Rich markup. All dynamic text is escaped, which also stops model output from injecting terminal markup.
- **D1:** CLI overrides skipped validation. `--workers -1` crashed with a traceback, and `--workers 500` bypassed the cap. Both now exit with code 2 and a clear message. `run_batch()` validates `max_workers`.
- **D2:** cached settings ignored later environment changes. Added `reload_settings()`; long-lived processes build `Settings` explicitly.
- **D3:** an empty Art Director result counted as success. It is now re-requested once, then raises `OutputParsingError`.
- **D4:** the Manager's output was never validated. A degenerate brief (no headings, or under 60 words) is re-requested once, then raises. A brief that is only missing a section is accepted, with a warning.
- **D5:** a raising `on_result` callback aborted the batch and lost the completed results. It is now logged and the batch continues. The docstring now correctly says the callback runs on the calling thread.
- **D7:** the eval grounding check passed on stop-words. It now requires the product's first distinctive name token.
- **D10:** the dependency `openai>=1.30` had no upper bound. Fresh installs resolved the 3.x SDK, which uses a different HTTP transport (`httpx2`), and the test suite failed to collect. It is now constrained to `openai>=1.30,<3` (ADR-021).
- **D8:** every agent shared one `max_tokens`. Per-agent overrides now reach the request; for example, `CF_AGENT_OVERRIDES={"manager": {"max_tokens": 1500}}`.

## [1.1.0] - 2026-07-05

Robustness pass: harden the pipeline against real-world, adversarial, and
non-English input, and add a measurement layer for it.

### Added

- **Input bounds** on `CampaignBrief`: every field now has a maximum length and
  the channel list is capped in both count and per-item length, so oversized
  input is rejected at the boundary before it inflates prompt size and cost.
- **Copywriter self-repair**: a malformed JSON response is re-requested once with
  the parse error fed back, so a single bad response no longer aborts the whole
  campaign.
- **Truncation detection** in `LLMClient`: a response cut off at the token limit
  (`finish_reason == "length"`) now raises `LLMError` instead of silently
  returning a partial brief.
- **Evaluation harness** (`evals/`): a diverse, deliberately adversarial brief
  corpus plus a scorer that measures real-model completion, grounding, and
  prompt-injection resistance. Runs offline (deterministic fake model) or against
  a live provider, and exits non-zero below a configurable pass-rate gate.

### Changed

- `CampaignResult.save()` writes output files with an atomic, collision-safe name
  (exclusive create plus a numeric suffix) and now accepts a string path as well
  as a `Path`.

### Fixed

- **Silent data loss** when two results shared a timestamp-second and slug
  (routine in a concurrent batch, and universal for non-Latin product names,
  which all slugify to the same fallback): the previous `save()` overwrote the
  earlier file. Output files are now guaranteed distinct.

[Unreleased]: https://github.com/syed-waleed-ahmed/Campaign-Forge/compare/v3.1.2...HEAD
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

## [1.0.0] - 2026-07-05

The project was re-engineered from an initial prototype into a production-grade,
installable package (`campaign_forge`).

### Added

- Installable package with a `campaign-forge` console entry point and
  `python -m campaign_forge` support.
- Typed, validated domain models (`CampaignBrief`, `CopyContent`,
  `CampaignResult`) built on Pydantic.
- A resilient `LLMClient` with retries, exponential backoff with jitter,
  `Retry-After` awareness, per-request timeouts, and empty-response detection.
- `CampaignWorkflow.run_batch()` for concurrent, order-preserving batch
  processing with per-item error isolation.
- A `BaseAgent` abstraction shared by the research, copywriter, art-director,
  and manager agents.
- A command-line interface with `run` and `batch` subcommands, Rich rendering,
  and machine-readable `--json` output.
- Output persistence: each result is saved as Markdown and JSON.
- Configuration via `pydantic-settings` (environment variables and `.env`) with
  no import-time side effects and lazy API-key resolution.
- Structured logging to stderr on a dedicated namespace.
- A typed exception hierarchy (`CampaignForgeError` and subclasses).
- A fully mocked test suite (no network or API key required) with continuous
  integration on Python 3.10-3.12.
- Project documentation: `README.md`, `docs/ARCHITECTURE.md`, `CONTRIBUTING.md`,
  `.env.example`, and an MIT `LICENSE`.
- Tooling: `pyproject.toml`, Ruff (lint and format), `mypy --strict`, pytest with
  coverage, and pre-commit hooks.

### Changed

- Replaced the ad-hoc `src/` module layout and dictionary-passing pipeline with a
  typed, validated, dependency-injected architecture.
- Configuration no longer raises at import time; a missing key is reported only
  when a model call is attempted.

[1.0.0]: https://github.com/syed-waleed-ahmed/Campaign-Forge/releases/tag/v1.0.0
