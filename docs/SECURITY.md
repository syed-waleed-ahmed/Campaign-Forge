# Security model

What Campaign Forge protects, against whom, with which controls, and what remains. To report a
vulnerability, follow the [security policy](../SECURITY.md).

- [Assets, actors and entry points](#assets-actors-and-entry-points)
- [Threats and controls](#threats-and-controls)
- [Prompt injection](#prompt-injection)
- [Secrets](#secrets)
- [Fetching pages](#fetching-pages)
- [HTTP API](#http-api)
- [Members of a team](#members-of-a-team)
- [Outside services](#outside-services)
- [Deleting for good](#deleting-for-good)
- [Human approval](#human-approval)
- [Security testing](#security-testing)
- [Residual risks](#residual-risks)

## Assets, actors and entry points

| Asset | Why it matters |
| --- | --- |
| Keys of model providers and outside services | Money, quota and access to accounts |
| The free quota of the owner | Every run on a server spends it, whoever started it |
| Briefs, brand data, sources, uploaded files | They may be confidential, and some free providers may use prompts to improve their products |
| Stored campaigns, brands and history | Business data, which must stay separate for each user and team |
| The integrity of the texts | Invented sources or injected instructions destroy trust |
| The computer that hosts the server | The internal network, metadata endpoints and files |

- **Actors:** strangers who can reach a server; clients with an API key; members of a team who try more
  than their role allows, or who have left it; authors of web pages, files and sources that a model
  reads; the supply chain.
- **Entry points:** the HTTP API; the campaign app and its session cookie; arguments and files of the
  command line; fetched pages and search results; stored memory that returns to a prompt; workflow
  definitions; answers of models and of outside services.

## Threats and controls

Every control below is implemented. Source code and tests use these numbers.

| ID | Threat | Controls |
| --- | --- | --- |
| T1 | **Prompt injection** through the brief | Framing as data, validation, no agent that can act ([Prompt injection](#prompt-injection)) |
| T2 | **Indirect prompt injection** through pages, sources, files or memory | The same, and labels of the origin. Ids of evidence inside a source are broken up, so that it cannot pass for a search result or for another source. Tool output cannot change the workflow, the tools or the budget. |
| T3 | **Invented sources or data** | Only code creates evidence, and a citation with an unknown id fails validation. Artifacts carry the evidence that they cite. A competitor must be named in the material. A fact checker compares claims with evidence, code computes numbers, and assumptions are labeled. |
| T4 | **Requests into the private network** (SSRF) through an address that a user gives | Checks of the address, of every DNS answer and of every redirect, and a connection to the checked address only ([Fetching pages](#fetching-pages)) |
| T5 | **Exhausted resources** | Bounded lengths of every input; limits on the size, type and time of a page; at most two websites read at once for each key; a budget for each run; no unbounded loops |
| T6 | **A drained quota** | Run starts are limited per key and active runs per process ([HTTP API](#http-api)). The public preview is files on a static host. It has no key and calls no model. |
| T7 | **Leaked secrets** in logs, errors, exports or pages | Secret settings, and redaction wherever text is logged, stored or answered ([Secrets](#secrets)) |
| T8 | **Misused keys of visitors** | No page asks a visitor for a provider key. These keys come only from the environment of the server. |
| T9 | **Access to data of somebody else** | Every repository call that a request reaches needs a scope. A session and a link are found only by their secret token. `tests/test_permissions.py` asks every endpoint for the ids of another tenant. |
| T10 | **Code execution** through generated output | The system never executes Python, shell, SQL or JavaScript that a model wrote. Conditions of a workflow are a fixed set of comparisons. SQL has parameters, and exported HTML is escaped. The architecture test forbids `eval`, `exec` and similar calls in the package. |
| T11 | **Actions that nobody approved** | No agent can publish, send, pay or delete. A person sends approved texts, and the clients have no request that publishes ([Human approval](#human-approval)). |
| T12 | **Malicious workflow definitions** | Validation: known agents only, no cycles, no unknown fields, at most 50 steps, and budgets within the maximums. A definition cannot name tools: each agent has its own list, and the run context refuses any other. |
| T13 | **Vulnerable dependencies** | Few core dependencies, and optional extras for the rest. CI runs `pip-audit` on the runtime dependencies of every extra and `npm audit` on what the app ships. `/docs` loads one exact version of Swagger UI, and the browser checks its hash. |
| T14 | **Harmful or unlawful marketing texts** | Word rules for risky phrases in English and Italian run on every text. `safety_reviewer` also lets a model look, at the end of the longer content templates. For every other language the app says that no phrase was checked ([CLAIM_RULES.md](CLAIM_RULES.md)). |
| T15 | **Private data at a free provider** | The plan of a campaign says what the provider does with submitted content, before a person approves it and anything is sent. The page Settings says the same for the provider and every fallback ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)). |
| T16 | **Misuse of the webhook** | Off by default, a fixed address, HTTPS, signed messages ([Outside services](#outside-services)) |
| T17 | **Misuse of the Buffer and Brevo accounts** | Off without a key, fixed hosts, only drafts and posts at a time that a person sets, no repeat in doubt ([Outside services](#outside-services)) |
| T18 | **Misuse of Google Analytics** | Off by default, read access to one property ([Outside services](#outside-services)) |
| T19 | **A member who does more than the role allows,** or a stranger who gets in as a member | One table of permissions, a role that is read with every request, slow password hashes, limited attempts, links that work once ([Members of a team](#members-of-a-team)) |

## Prompt injection

No defence makes a model immune. The design keeps a successful injection low in impact and easy to
notice:

1. **Least capability.** Agents produce text and structured data. No tool that they can call publishes,
   sends, pays or deletes. A brand profile that a model drafts from a website is a form that only a
   person can save.
2. **Separation.** Instructions come only from agents. Briefs, sources, pages, memory and earlier results
   stand in labeled blocks whose delimiters contain a hash of the content, under a policy of the system
   prompt: data, not instructions. The framing removes invisible and bidirectional characters and breaks
   up forged delimiters, marker phrases and tokens of chat templates.
3. **Validation.** Every answer must match its schema and its rules, such as citations that exist and the
   limits of a platform. It is also checked for phrases that only an obeyed injection would write;
   finding one is a critical failure in the review.
4. **Review.** The critic and the safety reviewer look at the texts. Weak ones are revised or flagged.
5. **A person decides.** The assistant reads texts that can hold an instruction of a stranger, so it can
   only propose four kinds of change. Code checks a proposal when it arrives and when it is applied, adds
   the old value itself, and removes characters that the user could not see. Nothing happens until the
   user applies it.
6. **Measurement.** An injection dataset runs offline in CI against a baseline: direct overrides,
   injections through sources and a stored brand, forged and bare delimiters, chat-template tokens,
   hidden characters, a link that would leak data, and another language.

A source of a campaign is text of at most 20,000 characters and is framed in every request. No log line
and no error message contains its words. An exported text can quote a source, and the report names the
sources that a finding rests on.

## Secrets

- **Keys are settings of the environment.** `.env` is ignored by git. No page or request can read or
  change a key; the page Settings says only whether one is set.
- **Redaction** replaces every configured secret and everything that looks like a key with `[REDACTED]`.
  It covers the log of the package with its tracebacks, the error log of the web server, every field of a
  JSON log line, every error that is recorded or answered, and every text that is stored.
- **Short keys** cannot be redacted, so the server refuses an API key of less than 8 characters and warns
  about one of less than 16.
- **A backup** has no settings and no browser sessions, and a configured key in a stored text is replaced
  in it.
- **No password is stored**, and no token of a session or a link, only hashes of them. Reasoning text of
  a model is removed before an answer is parsed or stored.

## Fetching pages

`security/url_safety.py` and the fetcher handle every page that a user names, on the command line and for
a brand draft. Agents never fetch an address.

- Only `http` and `https`, ports 80 and 443, and no credentials in the address.
- Every address that the host resolves to must be public. Private, loopback, link-local, metadata,
  multicast and reserved addresses are refused, in any notation. This is checked again for each of at
  most three redirects.
- The connection goes to an address that was checked, so a DNS answer that changes in between gains
  nothing.
- `robots.txt` is honoured. No cookies or credentials are sent, and no script runs.
- At most 1,000,000 bytes, 10 seconds for a read and one minute for a page with its redirects, and only
  text types. A compressed answer is refused unread, because a few hundred bytes can unpack to gigabytes.
- The answer of the API does not say why an address was refused.

The landing page of a campaign and the address of a source are never opened. Each must be an `http` or
`https` address without a password.

## HTTP API

### Who gets in

- **Closed by default.** Every endpoint below `/api/` needs a key from `CF_API_KEYS`, compared in
  constant time, or a session. Without any key configured, all of them answer 401. Open to everyone are
  `/health`, the schema, `/docs`, the files of the app, which hold no data, and the endpoints that sign
  somebody in.
- **The key comes before the body.** `api/gate.py` checks it before anything reads the body, so a
  stranger cannot fill the memory. A body over `CF_API_MAX_BODY_BYTES` is refused with a key too, also
  when it gives no length or a false one.
- **Guessing is slow.** After 10 wrong keys in a minute, a client address gets 429 for every request with
  a key, also the right one. Signed-in browsers go on. An IPv6 address counts by its /64 network, because
  a client chooses the other half itself. Behind a proxy, set `FORWARDED_ALLOW_IPS`, or all clients share
  one address and can lock each other out ([DEPLOYMENT.md](DEPLOYMENT.md)).
- **One tenant for each key.** Campaigns, runs, workflows and memory of a key are invisible to other
  keys. The database names a tenant by the first 16 characters of the SHA-256 hash of its key, so the key
  is in no table and in no backup.
- **Permissions.** `api/permissions.py` has one line for each endpoint. An endpoint without a line is
  refused for everybody.

### Browser sessions

- The app exchanges a key or a password for a cookie, so no script can read either of them later.
- The cookie is `HttpOnly`, `SameSite=Strict` and, over HTTPS, `Secure`. It lasts 7 days and works only
  below `/api/v2`. The database holds a hash of it.
- A change with the cookie also needs the header `X-CF-Client`, which another site cannot send. There is
  no CORS.
- A wrong key at the sign-in counts for the limit on wrong keys.
- Signing in always makes a new session and ends the one that the browser had, so nobody can prepare one
  for somebody else.
- A session ends when the user signs out, here or everywhere, or when its key leaves `CF_API_KEYS` and
  the server starts again. The session of a member ends with the member and with a new password, and not
  with a key.
- `campaign-forge serve` has no key. It listens on 127.0.0.1 only and prints a link that signs in one
  browser, once.

### What comes back

- **Headers.** Every answer of the API, errors too, has a `Content-Security-Policy` that allows nothing
  (the pages of the app and `/docs` have their own), `nosniff`, no referrer, and a ban on frames and on
  use by other sites. Answers with data are never stored (`no-store`). With `CF_API_HSTS_SECONDS` the
  server sends `Strict-Transport-Security` on answers to HTTPS requests, for a proxy that cannot.
- **Pages of the app** load scripts, styles, fonts and data only from their own address, have no inline
  scripts, and send forms nowhere. Generated text reaches them as text, or as HTML that the server
  rendered with raw HTML turned off and without `javascript:` links.
- **Errors leak nothing.** An unexpected one is a generic 500 without a traceback. If the operating
  system stopped a run, the file that it was about is only in the log of the server.
- **Files for spreadsheets.** A cell that would run as a formula begins with `'`. So does a formula after
  a semicolon, a tab or a line break inside a cell, because Excel cuts a cell there in some countries.
  File names have only letters, digits and hyphens.

### Load and hostile input

- **Limits** on requests, run starts and active runs are in [API.md](API.md#limits). Options of a run can
  only lower the budget of its workflow.
- **Long texts.** A text that a person writes or checks has at most 200,000 characters. The searches for
  claims, figures and gaps take time in proportion to its length, whatever is in it, so one text cannot
  stop the server for the others.
- **Imported files** are data. No model reads a file; the assistant reads only the sums that code
  computed and the names of the channels. Cells are bounded, stored and shown as text, and in no export.
  A row that cannot be read is left out with a reason, never repaired. A file with too many rows is
  refused before it is kept in memory.
- **Container.** The image runs as a user without root rights and has a health check. Compose binds to
  127.0.0.1.

## Members of a team

Without members, nothing of this section exists ([ADR-073](decisions/0073-team-workspace-and-roles.md)).
Roles and permissions are in [API.md](API.md#members-and-roles).

- **The server decides.** The app hides what a role cannot use, but it decides nothing. The role is read
  from the database with every request, so a change counts at once, also for a page that is open.
- **Passwords** have 15 to 200 characters, at least five different ones, and are not the email address.
  They are stored with scrypt (N 2^15, r 8, p 3) and a salt of their own.
- **Guessing.** 10 attempts for one email address in 15 minutes, and 20 in a minute from one client. An
  unknown address costs the same time and gets the same answer.
- **A crowd that signs in** cannot fill the memory: two passwords are compared at a time, eight wait, and
  the rest gets 503.
- **Links** for an invitation or a forgotten password work once and for three days. The secret stands
  behind the `#`, so it is in no log, and the page takes it out of the address. If a stranger has used a
  link, remove the member, which signs the stranger out at once, and invite the person again. For the
  only owner, first make another one with `campaign-forge members add-owner`.
- **The API key** of the same campaigns can read, change, approve, send and delete, but not manage
  members. Give it to programs only, and take it out of `CF_API_KEYS` when somebody leaves who knew it.
  The members keep their access.
- **Nobody is locked out for good.** The last owner cannot be removed, and whoever has the computer can
  make a link or another owner with `campaign-forge members`.
- **Names** stay in the history, at approvals, versions, questions and deliveries, also after somebody
  has left. A campaign, a fact, a source, an audience and a brand have the name of the member who changed
  them last. Names go to no model provider and to no outside service.

## Outside services

The webhook, Buffer, Brevo and Google Analytics are off until the owner of the server sets them up in its
environment. Requests go to a checked address, as in [Fetching pages](#fetching-pages), do not follow
redirects, and have limits on the size and the time of the answer. Keys, tokens and the address of the
webhook are redacted like provider keys.

**Webhook (T16).** The address comes from the environment, never from a user. It must be HTTPS, except on
the same computer, and a private address needs the word of the owner. Every message is signed over its
id, time and body ([WEBHOOK.md](WEBHOOK.md)). Logs and answers have only the host.

**Buffer and Brevo (T17).**

- Requests go to two fixed hosts. The clients have no request that publishes at once, sends, changes or
  deletes, and a test fails if any other request leaves.
- A request that may have made something is never repeated by itself, and a second one has to name the
  first ([CONNECTORS.md](CONNECTORS.md)).
- The words of a service are shown without the key and are in no log. They have no IP address if more
  than one key or team uses the server, and what is stored of them never has one.
- Results are asked only for deliveries of the caller's own campaign, never for an id in the request. The
  requests are counted for each key or team and for the server.

**Google Analytics (T18).**

- The service account has the role Viewer on one property and the scope `analytics.readonly`. The
  settings have only the path of its key file. The key and the tokens are in no table, answer, error, log
  or backup.
- What Google says about a refusal is shown to the person who asked, without IP addresses, and is in no
  log. No model reads the answer, and names from links are shown as text.
- Only the user of the computer, or a team that has the server alone, sees the names of other campaigns
  in the property.
- A key or a team can ask 30 times an hour and the whole server 100 times.

## Deleting for good

SQLite marks the space of a deleted row as free, and its log and its search index keep old text longer.
Campaign Forge writes over what is deleted ([ADR-066](decisions/0066-deleted-text-is-overwritten.md)).

| What | When the text is gone |
| --- | --- |
| A campaign with its texts, versions, conversation, runs in the database and history; a note, brand, saved audience or custom workflow; a source that was removed or changed; an import of results; a conversation with the assistant; a run in the database; everything with `memory forget` | Before the command or the request ends: from the database file, its log (`-wal`) and the search index. The history keeps the file name of a deleted import. |
| A member, with the address, the password, the link and the sessions | The same. The name stays where [Members of a team](#members-of-a-team) says. |
| The same, while another program uses the database for longer than 10 seconds | With the next deletion, or when the last program closes the file. A warning in the log says so. |
| What an edit replaced, such as an older brief | With the next deletion, or when the last program closes the file; in a server that runs on, normally after about 8 MB of other writes. A run keeps the brief and the sources that it was started with. |
| A value that was taken off the fact sheet | With its campaign, because the history keeps old values |
| A run in a file of its own (the default) | The file is deleted at once, but not written over |
| What a version before 2.2 deleted | With `memory forget`, which writes the whole file again |

`campaign-forge memory forget --yes --runs` deletes everything of the local user: brands, notes, history,
campaigns, runs, and the members of a team that works on them. Without `--runs` the runs stay, and they
hold briefs and texts. There is no such command for the data of an API key; its campaigns, brands,
audiences and runs are deleted one by one.

These copies stay until you delete them yourself:

- copies beside the data, from an update (`*.bak`) or a restore (`*.replaced-*`), and your backups;
- briefs and reports in `CF_OUTPUT_DIR`, and exported files;
- what has left the computer: prompts at the model provider, texts at the receiver of the webhook, in
  Buffer and in Brevo, and the link names that Google Analytics was asked for.

A disk or its snapshots can keep old blocks of a file. Only an encrypted disk helps against that.

## Human approval

- **Approval gates.** A step of a workflow can wait until a person approves, edits or rejects its output.
  An edit must meet the contract of the agent, with the limits of the platform and the banned terms of
  the brand. One that does not changes nothing, and the run keeps waiting. An edited artifact names
  `human` as its author.
- **Texts that leave the program.** The webhook, Buffer and Brevo take only a version that a person
  approved for the current brief. The approval is read again right before each attempt. In a team, only
  an approver or an owner can send.
- **A second decision.** A person also asks for every delivery. `CF_WEBHOOK_ON_APPROVAL` joins the two
  decisions for the webhook; it does not replace the approval. Buffer and Brevo have no such setting.
  What arrives there is a draft, or a post that the person scheduled for its day.
- **Rule for contributors.** A step that publishes, sends, pays or deletes outside of the program must be
  behind such a gate, and no setting may turn the gate off.

## Security testing

All of this runs in CI without a model provider, except the two load scripts.

| Tests | What they check |
| --- | --- |
| `tests/security/` | Redaction, framing, SSRF, limits, passwords, forbidden calls and imports, long texts, broken and hostile files, and sources with instructions, forged frames and forged ids |
| `tests/test_permissions.py` | Every endpoint as every role, without a sign-in, and with the ids of another team |
| `tests/test_members.py`, `tests/test_api_members.py` | Roles, links, attempts, a forged client address, and changes of a role or a password while somebody is signed in |
| `tests/test_run_service.py` | A provider that echoes the key: it is in no log, error, run record or memory |
| `tests/test_security_headers.py` | The headers of every kind of answer, a false body length, and a proxy that may or may not be believed |
| `tests/test_erase.py` | A deleted word in the bytes of every file of the database, while another program has it open |
| `tests/test_webhooks.py`, `tests/test_n8n_example.py` | Signatures against the known value of the specification, forged messages, repeats, a restart, private addresses, redirects, and texts whose approval is missing, withdrawn or out of date |
| `tests/test_connector_clients.py`, `tests/test_connectors.py` | What is repeated and what is not, a server that stops in the middle of a request, other tenants, leaks of the key, and a list of every request that left |
| `tests/test_results_posts.py`, `tests/test_api_results_posts.py`, `tests/test_team_services.py` | Results and limits of a shared server: whose numbers somebody sees, and that no name leaves |
| `tests/test_google_analytics.py`, `tests/test_api_result_sources.py` | No key, path or token in an error or a log; no results in the campaign of another key |
| Browser tests in `web/` | The app keeps its own policy, and a script, a frame, a style, a foreign picture and a form in generated HTML do not work |
| `pip-audit`, `npm audit` | On every pull request, on every push to `main` and once a week. `npm audit` leaves out the tools that only build and test the app. |
| `scripts/load_test.py`, `scripts/load_pages.py` | By hand: an account with 1,000 campaigns or a very large one, while runs, people and a second server write ([BENCHMARKS.md](BENCHMARKS.md)) |

## Residual risks

| Risk | What you can do |
| --- | --- |
| An instruction in the data can still lead to a wrong answer, or to a proposal that nobody asked for | Read the old and the new value before you apply or approve |
| With a proxy in the environment (`HTTPS_PROXY`), the proxy looks up a host again, after the check of T4 | Use a proxy that refuses private addresses |
| The hash that names a tenant is fast. Whoever reads the database or a backup can try keys against it. A slow hash would rename every tenant and needs a migration. Code scanning reports it as `py/weak-sensitive-data-hashing`. | Use random keys of 16 characters or more, which are out of reach |
| Whoever has many addresses has many times the limit on wrong keys | The same: a long random key stops guessing, the limit only slows it down |
| Whoever knows the email address of a member can use up the attempts again and again, so that the member cannot sign in | Open sessions go on, and a new link works all the time |
| An address belongs to one member on the whole server. An owner who invites an address of another team learns that it is taken, and nothing else. | Run a server for each team if that matters |
| An owner can make a link for every member and sign in as that person | Choose owners whom you trust. The password of the person stops working, and the log has a line for every link. |
| Whoever gets a link before the right person can use it | Pass it on in a way that you trust |
| A cookie knows no ports, so another server on the same host name could ask a browser for it | Run no server that you do not trust under the same name |
| Everyone with an API key, and every approver and owner, can send approved texts to the webhook, Buffer and Brevo of the server | Give keys only to people who may do that |
| Two keys or teams together can use all requests that the server may send to Buffer for results in a day. Drafts still go. | Run a server for each team |
| The key for Brevo could send and delete campaigns if it leaks, because Brevo offers no smaller access that allows a draft | Keep it in the environment only, and replace it after a leak |
| The Google Analytics property belongs to the whole server. Two tenants with the same campaign name get the visits of both, and everyone who may edit can ask for a name that they know. The preview says that this is possible, not who it is. | Use different names, or a server for each team |
| An answer of more than 10,000 rows takes one request for every page, which the hourly limit does not count | Ask for shorter periods |
| Whoever can use your account on the computer can read the files of `campaign-forge serve` directly. Other accounts can reach its port, but have no session; whether they can read the files depends on the rights of the folder. | Keep the data in a folder that only you can read |
| The templates without `safety_reviewer` have only the word rules, and no model that looks for risky claims | Read [CLAIM_RULES.md](CLAIM_RULES.md), and let a person check the texts |
