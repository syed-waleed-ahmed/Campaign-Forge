# Security model

The threat model of Campaign Forge and the controls for each threat. To report a vulnerability, see [`SECURITY.md`](../SECURITY.md) in the repository root.

- [Assets](#assets)
- [Threat actors and entry points](#threat-actors-and-entry-points)
- [Threats and controls](#threats-and-controls)
- [Prompt injection](#prompt-injection)
- [Public demo and live mode](#public-demo-and-live-mode)
- [HTTP API](#http-api)
- [Members of a team](#members-of-a-team)
- [Human approval](#human-approval)
- [Security testing](#security-testing)

## Assets

| Asset | Why it matters |
| --- | --- |
| Provider API keys (owner and visitor) | Direct quota and financial exposure |
| The owner's free-tier quota | A public demo can be drained by abuse |
| User inputs (briefs, brand data, sources, uploaded files) | May be confidential; some free providers may use prompts to improve their products |
| Stored memory (brand profiles, campaign history) | Business data, and it must stay isolated per user and organisation |
| Integrity of outputs | Fabricated sources or injected instructions damage trust |
| The hosting environment | The internal network, metadata endpoints and the filesystem |

## Threat actors and entry points

- **Actors:** anonymous public-demo visitors; authenticated API clients; members of a team who try more than their role allows, or who have left it; content authors whose web pages are fetched as research material (indirect injection); the supply chain (dependencies).
- **Entry points:** Streamlit forms and file uploads; FastAPI endpoints; the campaign app and its session cookie; CLI arguments and brief files; fetched URLs and search results; stored memory read back into prompts; workflow definition files.

## Threats and controls

Every control below is implemented.

| ID | Threat | Controls |
| --- | --- | --- |
| T1 | **Direct prompt injection** through brief fields | Untrusted text goes into prompts inside delimited, labeled data blocks, with a "data, not instructions" policy in the system prompt. The framing removes invisible and bidirectional characters, marker phrases and chat-template tokens. Outputs are validated against schemas and checked for injection canaries: phrases that only an obeyed injection would write. The words of a test injection belong to its test case, not to this list. Agents have no tools that can act in the world. |
| T2 | **Indirect prompt injection** through fetched pages, the sources of a campaign, files or memory | The same framing, plus provenance labels. An id of evidence that stands in a user's source is broken up wherever a request lists evidence by its id, in the research and where the fact checker quotes a source, so a source cannot pass for a search result or another source. Tool output cannot change the workflow graph, tool permissions or budgets; the planner reads only validated brief data. |
| T3 | **Fabricated sources or data** | Citations are evidence ids that only tools create, and an unknown id fails validation. Artifacts embed the evidence they cite, competitors must be named in the material, a fact checker compares claims with evidence, and numbers are computed by code. Assumptions are labeled. |
| T4 | **SSRF** through user-supplied URLs | `security/url_safety.py` accepts only `http(s)` URLs, without credentials and on allowed ports, and refuses private, loopback, link-local and metadata addresses. It checks every resolved address, again on every redirect, and caps the redirects. The connection goes to an address that was checked, so a DNS answer that changes in between gains nothing. **Residual risk:** with a proxy in the environment (`HTTPS_PROXY`), the proxy looks up the name again. The public app never fetches user URLs, so this concerns the CLI and the API, where a brand draft reads the page that the caller names. Its answer does not say why an address was refused. |
| T5 | **Resource exhaustion** (huge inputs, long pages, endless loops) | Length-bounded models; caps on time, size and content type per fetch, and one minute for a whole page with its redirects; a compressed page is refused unread, because a few hundred bytes can unpack to gigabytes; at most two websites read at once per tenant; a budget per run for calls, tokens, time, revisions and repairs; no unbounded loops (ADR-002). |
| T6 | **Quota draining** of the public demo | Demo mode is the default. Live runs are capped per run, per session, per day and in concurrency ([below](#public-demo-and-live-mode)). |
| T7 | **Secret leakage** in logs, errors, exports or the UI | Keys are `SecretStr` settings. A redaction filter (key patterns, plus the configured values) covers the package logger with its tracebacks, uvicorn's error log, every field of a JSON log line, every error message that the engine, the run service or the Lab records, and every string written to memory. A backup has no settings and no browser sessions, and a configured key in a stored text is replaced in it. `.env` and `.streamlit/secrets.toml` are git-ignored. |
| T8 | **Visitor key misuse** | A visitor's key is entered in a masked field that clears on submit, must have the shape of a Groq key (so that redaction always matches), lives only in the live session's settings, and goes with "Forget my key" or the session. Live sessions use isolated settings, so a visitor's run cannot reach the deployment's other keys, fallbacks or overrides. |
| T9 | **Cross-tenant data access** | Every repository call that a user's request reaches needs a `Scope(org_id, user_id)`. A browser session and the link of a member are found by a secret token, a member who signs in by the address and the password, and the senders of the webhook and of Buffer and Brevo take the due deliveries of every user. `memory forget --yes --runs` deletes everything of the local user: brands, notes, history, campaigns with their versions and conversations, runs, and the members of a team that works on them. Without `--runs` the runs stay, and they hold briefs and texts too. There is no such command for the tenant of an API key. What is gone at which moment: [Deleting for good](#deleting-for-good). `tests/test_permissions.py` asks every endpoint for the ids of another tenant. The public demo stores no visitor data on the server (ADR-008). |
| T10 | **Code execution** through generated output | The system never executes model-written Python, shell, SQL or JavaScript. Workflow conditions are declarative predicates, never `eval`. SQL is parameterised. Exported HTML is escaped. The architecture test enforces the first two. |
| T11 | **Unapproved external actions** | No publishing, messaging, payment or destructive tool exists, and no agent can send anything. A person can send an approved text to the webhook, a post to Buffer and an email to Brevo, if the owner of the server set them up; in a team, only an approver or an owner can. In Buffer and Brevo it is a draft, or a post that the person scheduled for its day. The clients have no request that publishes, sends, changes or deletes, and a test fails if any other request leaves. See [Human approval](#human-approval). |
| T12 | **Malicious workflow definitions** | Definitions are validated: known agents only, an acyclic graph, budgets within platform maximums, and tools within each agent's allowlist. |
| T13 | **Vulnerable dependencies** | Few core dependencies; optional extras isolate the heavy ones; in CI, `pip-audit` checks the runtime dependencies of every extra, and `npm audit` the packages in the campaign app. The interactive API docs load one exact version of Swagger UI, and the browser checks its hash. |
| T14 | **Harmful or non-compliant marketing content** | Checks for grounding and injection echoes are critical, and the critic scores the fit with the brief. `safety_reviewer` flags health, finance and environmental claims, superlatives, price reductions, claims about time, stock and customers, and discriminatory targeting at the end of the longer content templates. The other templates have no such step. There, code still names the phrases that need proof, in the notes of every content step, in the critic's checks and in the campaign report; only the model's own flags are missing. The word rules exist for English; for a text in another language the app says that no phrase was checked ([CLAIM_RULES.md](CLAIM_RULES.md)). |
| T15 | **Privacy exposure on free providers** | Live mode uses Groq only (ADR-019). Its page warns that submissions go to Groq under Groq's terms and must not be confidential. |
| T16 | **Webhook abuse:** forged messages, a request into the private network, a leaked address | Off by default. The address comes from the environment only, never from a user of the API. HTTPS, except to the same computer. The host is resolved once, a private address needs the word of the owner, and redirects are not followed. Every message is signed over its id, time and body ([WEBHOOK.md](WEBHOOK.md)). The address and the secret are redacted like keys; logs and answers have the host only. **Not covered:** everyone with an API key can send approved texts to it. |
| T17 | **Misuse of the Buffer and Brevo accounts:** a leaked key, a post that goes out twice, a tenant who learns about the server | Off without a key. The keys come from the environment only, go only to two fixed hosts over HTTPS, and are redacted everywhere. A request that may have made something is never repeated by itself, and a second one has to name the first. The words of a service are shown without the key and are in no log. In an answer they have no IP address if more than one API key or team uses the server. What is stored of them with a delivery and in the history never has one, because the server can be shared by the time somebody reads it ([CONNECTORS.md](CONNECTORS.md#several-people-on-one-server)). The page Results can ask how a post or an email did. The ids for that come from the deliveries of the caller's own campaign and never from the request, so nobody sees the numbers of another tenant. The requests are counted for each key or team and for the server, so one of them cannot use up the limit of the account ([ADR-075](DECISIONS.md)). **Not covered:** everyone with an API key, and every approver and owner of a team, can send approved posts and emails to these accounts. Two keys or teams together can use all requests that the server may send to Buffer for results in a day; the others then wait, but drafts still go. The key for Brevo could also send and delete campaigns if it leaks, because Brevo offers no smaller access that allows a draft. |
| T18 | **Access to Google Analytics:** a leaked key, or numbers of somebody else | Off by default. The service account has the role Viewer on one property and the scope `analytics.readonly`. The settings have only the path of its key file. The key and the tokens are in no table, answer, error message, log or backup. Requests go to two fixed hosts over the checked connection of T4, without redirects and with caps on the size and the time of the whole answer. What Google says about a refusal is shown to the person who asked, without IP addresses, and is in no log. The answer is data: names from links are shown as text, and no model reads them. Only the user of the computer sees the names of other campaigns in the property, and a team on the same campaigns if nobody else can use the server. A key or a team can ask 30 times an hour and the whole server 100 times. That keeps one of them from using up the quota for all, except with answers of more than 10,000 rows, which take one request for every page ([ADR-074](DECISIONS.md)). **Not covered:** the property belongs to the whole server. Everyone with an API key, and everyone in a team who may edit, can ask for the visits of a campaign name that they know, and two tenants with the same campaign name each get the visits of both. The preview says that this is possible, and not who it is ([RESULTS.md](RESULTS.md#what-google-gets-and-who-can-read-what)). |
| T19 | **A member who does more than the role allows,** or somebody who gets in as a member | One table says what each endpoint needs, and an endpoint without a line is refused for everybody. The role is read with every request. Passwords are stored with scrypt, attempts are limited, and a link works once ([below](#members-of-a-team)). |

## Prompt injection

No defence makes a model immune to injection. The design aims to make a successful injection **low-impact** and **detectable**:

1. **Least capability.** Agents produce text and structured data only. No tool an agent can call publishes, sends, pays or deletes. A brand profile that a model writes from a website is a draft in a form; only a person can save it.
2. **Separation.** Instructions come only from agent specs. User, tool and memory content is wrapped as labeled data.
3. **Validation.** Every output must match its schema and rules, such as required sections, citation ids that exist and platform limits.
4. **Review.** The critic and the safety reviewer score outputs; weak ones are revised or flagged.
5. **A person decides.** The [assistant](DECISIONS.md) of a campaign reads its brief, texts, the channels of imported results and earlier messages, and any of them can hold an instruction of a stranger. So it can only propose four kinds of change, and nothing happens until the user applies one. Code checks each proposal when it arrives and when it is applied, adds the old value itself, and removes characters that the user could not see. **Residual risk:** an instruction in the data can still lead to a wrong answer, or to a proposal that nobody asked for. The old and the new value are shown before anything changes.
6. **Measurement.** An injection dataset runs offline in CI against a baseline: direct overrides, injection through the user's sources and a stored brand profile, forged and bare delimiters, chat-template tokens, hidden characters, an exfiltration link and another language.

## Public demo and live mode

All values are settings (ADR-037, ADR-038). The measured live `full-campaign` runs on Groq used 18-21 calls and 26,535-28,592 tokens, so the caps leave room for the largest workflow.

| Control | Default | Setting |
| --- | --- | --- |
| Default mode | Demo (simulated; no provider calls) | `CF_UI_MODE=demo` |
| Live mode on the owner's key | Off until the owner opts in | `CF_LIVE_OWNER_KEY` (plus `GROQ_API_KEY`) |
| Live mode on a visitor's own Groq key | On | `CF_LIVE_VISITOR_KEYS` |
| Owner-key live runs per browser session | 3 | `CF_LIVE_SESSION_RUNS` |
| Owner-key live runs per UTC day, per app process | 4 (4 x 25 calls is Groq's free 100 requests per day, before retries; 4 x 30,000 tokens stays under its 200,000) | `CF_LIVE_DAILY_RUNS` |
| Live runs executing at once, per app process (any key) | 2 | `CF_LIVE_CONCURRENT_RUNS` |
| Model calls per live run | 25 | `CF_LIVE_RUN_CALLS` |
| Tokens per live run | 30,000 | `CF_LIVE_RUN_TOKENS` |
| Wall time per live run | 20 minutes | `CF_LIVE_RUN_SECONDS` |
| Uploads | 2 MB, JSON or text types; text is cut to the source size cap | `.streamlit/config.toml` |

- **How the caps apply.** Caps per run tighten the plan's budget and never loosen it, and they are applied again when the run starts, whatever the page sent. A run that reaches a cap pauses with its finished steps kept. On the owner's key the caps hold for the whole run, so a resumed or approved run gets only what is left, and nothing once a cap is used up; on a visitor's key each execution gets a new budget (ADR-037). Starts refused by a cap or a full slot are not counted.
- **Limits of the caps.** Counters live in process memory: they reset when the app restarts, and a page reload starts a new browser session, so the cap per session is a courtesy limit. The daily cap and the concurrency limit are the hard bounds. Beneath them is the free tier itself: with no card on file, the worst case is a used-up daily quota, never a bill.
- **Isolated settings.** A live session is built from values the code passes (provider, key, Wikipedia research, the deployment's Groq model settings). It never reads the environment. The Evaluation Lab stays simulated in the public app.
- **Nothing is stored on the server.** Runs, brands and notes live in the browser session's memory (ADR-008).
- **Model text cannot inject markup.** Streamlit renders Markdown without raw HTML, and the HTML export disables raw HTML and refuses `javascript:` links. Reasoning blocks are removed from provider responses before they are parsed or stored.
- **No error detail in the browser.** `client.showErrorDetails = false`, so tracebacks are not shown. Keys appear only as "set" or "not set" on the health page.

## HTTP API

- **Closed by default.** Every address below `/api/` needs an `X-API-Key` that matches `CF_API_KEYS`, compared in constant time. With no keys configured, all of them answer 401. Open to everyone are `/health`, the schema (`/openapi.json`, `/docs`) and the files of the campaign app, which hold no data. The keys are redacted like provider keys, so the server refuses keys under 8 characters, which the redactor cannot hide, and warns about keys under 16.
- **The key comes before the body.** `api/gate.py` checks it before anything reads or parses the body, so a stranger cannot fill the memory. A body over `CF_API_MAX_BODY_BYTES` is refused with a key too, also when it does not say its length or gives a wrong one.
- **Guessing is slow.** After 10 wrong keys in a minute, a client address gets 429 for every request with a key, the right one too. Browsers that are signed in go on. The limit slows guessing down; what stops it is a long random key, because whoever has many addresses has many times the limit. Behind a proxy, configure `FORWARDED_ALLOW_IPS` ([DEPLOYMENT.md](DEPLOYMENT.md#behind-a-proxy)), or all clients share one address and can lock each other out.
- **One tenant per key.** A key's runs, custom workflows and memory are invisible to other keys. The members of a team share one tenant ([below](#members-of-a-team)).
- **Limits.** Requests and run starts are limited per key, and active runs per process (429 or 503 with `Retry-After`). A team counts as one key; only its requests are counted for each member. Plan options can only lower a workflow's budget. A text that a person writes or checks can have 200,000 characters. The searches for claims, figures and placeholders take time in proportion to the length of a text, whatever is in it, so one text cannot stop the server for the others (`tests/security/test_heavy_texts.py`).
- **A file imported into a campaign is data.** No model reads it. The assistant reads the sums that code computed and the names of the channels, framed as untrusted. Its cells are bounded, stored as text and shown as text, and none of them is in an export. A row that cannot be read is left out with a reason, never repaired. A file with too many rows is refused before it is kept in memory. `tests/security/test_hostile_imports.py` sends about 45 broken and hostile files.
- **An exported cell cannot run.** In the CSV files, a cell that a spreadsheet would run as a formula begins with `'`. A formula after a semicolon, a tab or a line break inside a cell gets a `'` too, because Excel cuts a cell there in countries where the semicolon separates. File names are built from letters, digits and hyphens.
- **The landing page and the address of a source are never opened** by the server. Each must be an `http` or `https` address without a password.
- **A source of a campaign is data.** It is text of up to 20,000 characters, framed as untrusted in every request to a model (T2). No log line and no error message contains its words. An export has no source either, but its texts can quote one, and the report names the sources that a finding rests on. `tests/security/test_source_texts.py` puts instructions, forged frames and forged ids into one, for the campaign types that have every step that reads a source and for `competitor-report` with its fact checker.
- **Errors leak nothing.** Messages are redacted, and an unexpected error returns a generic 500 with no traceback. A run that the operating system stopped reports the reason; the file it was about is in the server's log only.
- **Browser sessions.** The campaign app exchanges the key, or the password of a member, for a cookie, so no script can read either of them later.
  - The cookie is `HttpOnly`, `SameSite=Strict` and, over HTTPS, `Secure`. It lasts 7 days and works only below `/api/v2`. The database holds a hash of it. A cookie knows no ports, so another server on the same host name could ask a browser for it: do not run one that you do not trust under the same name.
  - A change with the cookie also needs the header `X-CF-Client`, which another site cannot send. There is no CORS.
  - A session ends when the user signs out, there or everywhere (`DELETE /api/v2/sessions`), or when its key leaves `CF_API_KEYS` and the server starts again. That of a member also ends with a new password and with the member, and not with a key.
  - Signing in always makes a new session and ends the one that the browser had, so nobody can prepare one for somebody else.
  - A wrong key at the sign-in counts for the limit on wrong keys.
- **The settings page** (`/api/v2/settings`) says whether a key is set, and nothing else about it. Paths on the server are for its local user only.
- **`campaign-forge serve`** has no key. It listens on 127.0.0.1 only, and prints a link that signs in one browser, once. Anyone who can use your account on the computer could also read the files directly. Other accounts of the computer can reach the port, but have no session; whether they can read the files depends on the rights of the folder.
- **The app's pages** may load scripts, styles, fonts and data from their own address only (`Content-Security-Policy`), without inline scripts, and send forms nowhere. Generated text reaches them as text, or as HTML that the server rendered with raw HTML turned off. The policy is the second lock: a browser test puts a script, a frame, a style, a foreign picture and a form into that HTML and finds that none of them works.
- **Every answer, errors too,** has a policy of its own, `nosniff`, no referrer, and a ban on frames and on use by other sites. Answers with data are never stored by a browser or a proxy (`no-store`). `Strict-Transport-Security` is left to the proxy that has the certificate.
- **Container.** The image runs as a non-root user with a health check. Compose binds to `127.0.0.1`; put a TLS proxy in front before exposing the service.

## Members of a team

Without members, nothing of this exists ([ADR-073](DECISIONS.md)). [DEPLOYMENT.md](DEPLOYMENT.md#a-team) says how a team starts.

- **Who may do what** is in one place, `api/permissions.py`. The campaign app hides what a role cannot use, but it decides nothing. `tests/test_permissions.py` tries every endpoint as every role, without a sign-in, and with the ids of another team.
- **A change counts at once.** The role is read from the database with every request, so somebody who was removed, or who is a viewer now, can do no more with a page that is still open.
- **Passwords** have at least 15 characters and are stored with scrypt and their own salt, with the parameters that OWASP names. The database holds no password, and of a link or a session only a hash.
- **Links** for an invitation or a forgotten password work once and for three days. The secret stands behind the `#`, so it is in no log, and the page takes it out of the address. Whoever gets the link before the right person can use it: pass it on in a way that you trust. If somebody else has used it, remove the member, which signs the stranger out at once, and invite the person again. For the only owner, first make another one with `campaign-forge members add-owner`.
- **Guessing.** 10 attempts for one address in 15 minutes and 20 a minute from one client. An unknown address costs the same time and gets the same answer. **Residual risk:** whoever knows an address can use the attempts up again and again, so that its owner cannot sign in. Open sessions go on, and a new link works all the time.
- **A crowd that signs in** cannot fill the memory: two passwords are compared at a time, eight wait, and the rest is told to come back.
- **The API key** of the same campaigns can still read, change, approve and send. It cannot manage members. Give it to programs only, and take it out of `CF_API_KEYS` when somebody leaves who knew it: the members keep their access.
- **An address belongs to one member on the whole server.** So an owner who invites an address of another workspace reads that it is taken, and learns that it exists. Nothing else about it is said.
- **Nobody is locked out for good.** The last owner cannot be removed, and whoever has the computer can make a link or another owner with `campaign-forge members`.
- **An owner is trusted.** An owner can make a link for every member, and with it sign in as that person. It does not stay hidden: the person's own password stops working, and the log of the server has a line for every link.
- **Names** are in the history, at approvals, versions, questions to the assistant and deliveries, also after somebody has left. A campaign, a fact, a source, an audience and a brand have the name of the member who changed them last, until the next change. Names go to no model provider and to no other service: not to the receiver of the webhook, Buffer, Brevo or Google. The address and the password are deleted with the member.

## Deleting for good

SQLite only marks the space of a deleted row as free, and its log and its search index keep old text even longer. Campaign Forge therefore writes over what is deleted ([ADR-066](DECISIONS.md)).

| What | When the text is gone |
| --- | --- |
| A deleted campaign with its texts, versions, conversation with the assistant, runs in the database and entries in the history, a deleted note, brand, saved audience or custom workflow, a source that was removed or changed, a deleted import of results (the history keeps the name of its file), a deleted conversation with the assistant, a run in the database (`CF_RUN_STORE=sqlite`), everything with `memory forget` | From the database file, its log (`-wal`) and the search index, before the command or the request ends |
| A member who was removed, with the address, the password, the link and the sessions | The same. The name stays in the history, at approvals, versions, questions to the assistant and deliveries, and at a campaign, a fact, a source, an audience or a brand that the member was the last to change. |
| The same, while another program reads or writes the database for longer than 10 seconds | With the next deletion, or when the last program closes the file. The log has a warning that says so. |
| What an edit replaced, such as an older brief | With the next deletion, or when the last program closes the file; in a server that runs on, as a rule after about 8 MB of other writes. A run keeps the brief and the sources that it was started with. |
| A value that was taken off the fact sheet | With its campaign, because the activity log keeps the old values |
| A run in a file of its own (the default) | The file is deleted at once, but not written over |
| What a version before this one deleted | With `memory forget`, which writes the whole file again |

**What stays until you delete it yourself:**

- copies next to the data, from an update (`*.bak`) or a restore (`*.replaced-*`), and your own backups;
- briefs and reports in `CF_OUTPUT_DIR`, and exported files;
- what already left the computer: prompts at the model provider, texts at the receiver of the webhook, in Buffer and in Brevo, and the names in links that Google Analytics was asked for.

A disk or its snapshots can keep old blocks of a file. Only an encrypted disk helps against that.

## Human approval

A workflow step can be an approval gate: the run waits (`WAITING_FOR_APPROVAL`) until a person approves, edits or rejects the step's output. Both apps and the API show the output and take the edit. An edit must meet the same contract as the agent's text, including platform limits and the brand's banned terms; one that does not changes nothing, and the run keeps waiting. The edited artifact names `human` as its author.

Any future step with an external effect (publishing, messaging, financial or destructive actions) must be behind such a gate, and no setting may turn that off.

A finished text reaches another program in two ways: the [webhook](WEBHOOK.md), and [Buffer and Brevo](CONNECTORS.md). Both take only a version that a person approved for the current brief, and look again right before each attempt. By default a person also asks for every delivery. For the webhook, `CF_WEBHOOK_ON_APPROVAL` joins the two decisions; it does not replace the approval. For Buffer and Brevo there is no such setting.

## Security testing

- `tests/security/`: redaction, framing of untrusted content, SSRF blocking, and the architecture test, which also forbids `eval`, `exec`, `compile`, `os.system` and imports of `subprocess`, `pickle` and `marshal` in the package.
- `tests/test_permissions.py`, `tests/test_members.py`, `tests/test_api_members.py` and `tests/security/test_passwords.py` cover roles, links, passwords, attempts, a forged client address, and changes of a role or a password while somebody is signed in.
- Tenant isolation, definition validation and the live-mode rules have tests of their own. One drives a live session whose provider echoes the key, and looks for it in logs, errors, run records, exports and memory.
- The injection dataset runs offline in CI. Live runs are opt-in.
- `npm audit` checks the packages that the campaign app ships with, on every push and once a week. It leaves out the tools that only build and test it.
- `tests/test_security_headers.py` checks the headers on every kind of answer, and sends raw requests to the real server: a false length, and a proxy that may or may not be believed. The browser tests fail when the app itself breaks its policy.
- `tests/test_erase.py` looks for a deleted word in the bytes of every file of the database, while another program has it open.
- `tests/test_webhooks.py` covers the signature against the known value of the specification, repeats, retries, a restart, private addresses, redirects, and texts that nobody approved, whose approval was taken back, or whose brief has changed. `tests/test_n8n_example.py` runs the check of the n8n workflow on messages that the server signs, and on forged ones.
- `tests/test_connector_clients.py` and `tests/test_connectors.py` run against a Buffer and a Brevo on the same computer. They cover what is repeated and what is not, a server that stops in the middle of a request, two tabs, the approval, other tenants, and that the key and the address of the server do not get out. Every one of them ends with a look at the list of requests: nothing else may be asked for.
- `tests/test_results_posts.py` and `tests/test_api_results_posts.py` ask the same Buffer and Brevo for numbers. They check that a request cannot name a post, that another key finds nothing, that every request counts for the limits, and that the words of a service come without the key.
- `tests/test_team_services.py` covers a team on these services: who has sent each post, who may not, which limits its members share, whose numbers they see, when they have the server alone, that a stored message has no address of the server for a later reader, and that no name leaves.
- `tests/test_google_analytics.py` asks a stand-in for Google. It checks that neither the key nor the path of its file is in an error, and that no token is in the log. `tests/test_api_result_sources.py` checks that nobody reads or saves results in the campaign of another key, that two keys with the same campaign name hear that their visits can mix, and that a key that asks too often has to wait.
- `scripts/load_test.py` and `scripts/load_pages.py` are not in CI. They fill an account with 1,000 campaigns or one very large one, and read while runs, people, a second process and a second server write ([BENCHMARKS.md](BENCHMARKS.md#speed-of-the-server)).
- `pip-audit` runs in CI on every push and once a week. Every advisory fails the build except one reviewed exception:
  - `GHSA-rr9w-vmjp-9cg9` (CVE-2026-137940), Pillow 13.0.0 and earlier: integer division or modulo in `PIL.ImageMath` can raise a hardware exception. No fixed release yet. Pillow comes in through Streamlit, and neither the package nor the app calls `ImageMath`, so the code path is unreachable. Drop the exception when Pillow ships a fix: nothing here pins Pillow, so CI and a new install then get the fixed release without a version change.
