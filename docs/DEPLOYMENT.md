# Deployment

Campaign Forge runs in three places, each on free tiers only. A preview of the campaign app, which needs no server, is on [GitHub Pages](#the-preview-on-a-static-host).

| Target | What runs | How it is checked |
| --- | --- | --- |
| **Streamlit Community Cloud** | The Streamlit app: demo mode, plus live mode on a visitor's or the owner's Groq key | Live at https://campaign-forge.streamlit.app/, checked in a browser after each release ([below](#after-a-code-push)) |
| **Your machine** | The CLI, the campaign app, the Streamlit app (demo, live or local mode), the evaluation harness | CI runs the tests on Python 3.11-3.13, and the campaign app in a browser |
| **Docker** | The campaign app and the HTTP API, with SQLite on a volume | CI builds the image, starts it, and calls the app and the API on every push |

The hosting choices and their limits were checked against each provider's own documentation ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md#hosting)). The architecture is in [ARCHITECTURE.md](ARCHITECTURE.md#deployment).

```mermaid
flowchart LR
    GH["GitHub repository<br/>branch main"] --> CI["GitHub Actions<br/>lint, types, tests, evals,<br/>the campaign app in a browser,<br/>Docker smoke test, audits"]
    GH -->|"cloned at a reboot,<br/>after each release"| SCC["Streamlit Community Cloud<br/>app/streamlit_app.py"]
    SCC --> DEMO["Demo mode<br/>offline responder, no key"]
    SCC --> LIVE["Live mode<br/>visitor key (session only)<br/>or owner key (secrets)"]
    LIVE --> GROQ[("Groq free tier")]
    CI -.->|"started by hand"| PREV["GitHub Pages<br/>preview of the campaign app"]
    DEV["Your machine"] --> CLI["CLI, campaign app,<br/>Streamlit app"]
    DEV --> DOCKER["Docker: campaign app,<br/>FastAPI and SQLite<br/>127.0.0.1:8000"]
```

## Streamlit Community Cloud

### First deployment

1. Fork the repository on GitHub, or use your own copy.
2. Sign in at [share.streamlit.io](https://share.streamlit.io/) with GitHub, and choose **Create app**, then **Deploy a public app from GitHub**.
3. Enter:
   - **Repository:** your fork;
   - **Branch:** `main`;
   - **Main file path:** `app/streamlit_app.py`;
   - **App URL:** the subdomain you want.
4. In **Advanced settings**, pick a Python version. The public demo uses 3.13; any of 3.11-3.13 works. Leave **Secrets** empty for a demo-only app.
5. Choose **Deploy**.
   - Streamlit installs `app/requirements.txt`, which sits next to the entry point and lists the core dependencies plus Streamlit.
   - The app imports `campaign_forge` from `src/`, so the package itself is not installed.

**No secret is needed.** The app starts in demo mode:
- every agent is answered by the deterministic offline responder;
- every output is labeled SIMULATED;
- nothing a visitor enters is stored on the server.

Visitors can switch to live mode with their own Groq key.

### Offering live runs on your own key (optional)

In the app's **Settings**, open **Secrets** and add:

```toml
GROQ_API_KEY = "gsk_..."
CF_LIVE_OWNER_KEY = "true"
```

Then reboot the app (see below).

- **Write the values as strings.** At startup Streamlit copies root-level secrets into environment variables, which is where the app's settings are read. It copies only strings, integers and floats, so a TOML `true` (a boolean) would be ignored.
- **Caps** ([SECURITY.md](SECURITY.md#public-demo-and-live-mode)): every live run is capped at 25 model calls, 30,000 tokens and 20 minutes, and at most 2 run at once. Your key also allows 3 runs per visit and 4 per UTC day. Change them with the `CF_LIVE_*` settings, written as strings (for example `CF_LIVE_DAILY_RUNS = "3"`).
- **Isolation.** Live sessions never read your other secrets. A visitor's run cannot reach another provider key, a fallback provider or a routing override.
- **No bill is possible.** Use a free Groq key with no card on file: the worst case is then a used-up daily quota.

To turn visitor keys off, add `CF_LIVE_VISITOR_KEYS = "false"`.

### After a code push

**The public demo needs a reboot after each release.** It is deployed under the repository's former name, so pushes do not reach it ([below](#renaming-the-repository-or-moving-the-entry-point)); a reboot clones the repository again.

An app deployed under the repository's current name pulls a push to `main` within a minute or so. Streamlit forgets modules it imported from `src/` only while a session is open to notice the change, so `campaign_forge/ui/reload.py` compares versions when a page loads and reads the current code after a release.

Between releases the version stays the same, so reboot such an app too if a change in `src/` must show at once. To reboot: open the app, choose **Manage app** (bottom right), then the menu, then **Reboot app**. Do the same after changing secrets.

Then check, in a browser:
1. The dashboard loads.
2. A simulated run completes in New Run, with a SIMULATED notice, the run graph and downloads.
3. Settings and Health shows the expected mode, and the Live mode section matches your secrets.

### Renaming the repository or moving the entry point

Community Cloud identifies an app by its GitHub coordinates: owner, repository, branch and entry-point path. If one of them changes, the app can become view-only, which means no reboot, settings or delete, only analytics. Streamlit's fix is to delete the app, make the change, then deploy it again with the same subdomain ([Streamlit docs](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/rename-your-app)). Copy the app's secrets first: deleting the app deletes them.

The public demo is deployed from `Multi-Agent-Workflow`, the former name of this repository. It works: it loads its code through GitHub's redirect and offers Reboot, Settings and Delete. But a push to `main` does not reach it, so it runs the code of its last reboot. Until it is deployed again from `syed-waleed-ahmed/Campaign-Forge`, reboot it after each release.

### Free-plan limitations

| Limitation | Effect on Campaign Forge | Mitigation |
| --- | --- | --- |
| Public apps only | The app and its source are public | Demo mode stores nothing; live data stays in the visitor's session |
| The app sleeps after about 12 hours without traffic | The first visit after that waits for a cold start | None needed |
| Small, shared CPU and memory | Live runs wait on Groq's rate limits anyway; at most 2 execute at once | `CF_LIVE_CONCURRENT_RUNS` |
| No durable filesystem; runtime files are lost on restart | Runs and brands live in session memory (ADR-008). Live-mode counters reset on restart. | The daily cap and Groq's own free quota bound the owner's spending |
| A reboot or sleep stops background threads | A live run in progress during a reboot is lost | Reboot when no one is mid-run; runs are capped at 20 minutes |
| One process, no second server | The HTTP API cannot run beside the app | Run the API locally or in Docker |

## Your machine

```bash
git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
cd Campaign-Forge
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[ui,api]"
cp .env.example .env                                  # add a provider's key for live runs
```

| Command | What you get |
| --- | --- |
| `streamlit run app/streamlit_app.py` | The public demo's behaviour: demo mode, and live mode with a key |
| `CF_UI_MODE=local streamlit run app/streamlit_app.py` | Your configured provider, with runs and memory stored like the CLI's (`CF_RUNS_DIR`, `CF_MEMORY_DB`) |
| `campaign-forge execute full-campaign --brief brief.json` | One workflow from the CLI, checkpointed and resumable |
| `CF_PROVIDER=fake campaign-forge execute full-campaign --brief brief.json` | The same with no key: simulated output, labeled as such |

**The campaign app** has to be built once, and again after an update, with [Node.js](https://nodejs.org/) 22.22 or newer. The app itself needs no Node.js.

```bash
cd web && npm ci && npm run build && cd ..
campaign-forge serve                                  # with CF_PROVIDER=fake: simulated, no key
```

- The command prints a link. Open it to sign in; it works once, and the browser stays signed in for a week.
- It listens on 127.0.0.1 only and uses the same campaigns, brands and runs as the command line.
- To let other people in, see [A team](#a-team).
- The first start after an update can add tables to `CF_MEMORY_DB`. It first writes a copy next to the file, named `campaign_forge.db.v<number>-<time>.bak`.

Live benchmarks run with `campaign-forge bench ...`, or in the Evaluation Lab of the Streamlit app in local mode. The quota is then your own.

## Docker

The image holds the campaign app and the HTTP API. The app is built inside, so your machine needs only Docker.

```bash
CF_API_KEYS=change-me-0123456789 docker compose up --build
# The app: open http://127.0.0.1:8000 and sign in with the key. The API:
curl -H "X-API-Key: change-me-0123456789" http://127.0.0.1:8000/api/v1/system/status
```

- The container runs as a non-root user and has a health check. Everything that is stored lives on the `forge-data` volume; [back it up](#back-up-and-restore).
- Compose publishes the port on `127.0.0.1` only. Put a TLS-terminating reverse proxy in front before exposing it beyond your machine ([below](#behind-a-proxy)).
- Provider keys come from `.env` when it exists. With `CF_PROVIDER=fake`, texts are simulated and no provider key is needed. CI uses that mode for its smoke test.
- Endpoints, errors and limits are in [API.md](API.md). The schema is in [openapi.json](openapi.json).

## A team

Several people can work on the same campaigns, each with a password and a role ([ADR-073](DECISIONS.md)).

| Role | Can |
| --- | --- |
| Viewer | read everything and download it |
| Editor | also write, generate, import and ask the assistant |
| Approver | also approve texts, change the status of a campaign, and send texts to the webhook, Buffer and Brevo |
| Owner | also delete campaigns for good, and manage the members |

1. **Run the server** where everybody can reach it: `python -m campaign_forge.api`, or [Docker](#docker), behind a [proxy with a certificate](#behind-a-proxy). `campaign-forge serve` is for one person on one computer. The members need no API key. `CF_API_KEYS` is for programs, and Compose asks for one in any case: choose a long one.
2. **Make the first owner** on that computer, with the address that people will open:

   ```bash
   campaign-forge members add-owner "Ada Rossi" ada@example.com --address https://campaigns.example.com
   docker compose exec api campaign-forge members add-owner ...       # in Docker
   ```

   The command prints a link. Ada opens it and chooses a password. She sees the campaigns that were there before. `--key 1` gives her those of the first key in `CF_API_KEYS`, so that a program with this key works on the same ones; `--key 0` those of this computer. Without it, the command takes the ones that are there, and asks if there are several.
3. **Invite the others** in **Settings**, **Members**. For each person the app shows a link that works once and for three days. The app sends no email: pass the link on yourself, to this person only.

- **Somebody forgot the password, or cannot sign in after too many attempts:** an owner makes a new link in **Settings**, **Members**. If it is the only owner: `campaign-forge members link ada@example.com --address ...`.
- **Somebody leaves:** remove the member. Every browser of this person is signed out at once, and the history keeps the name. If the person knew an API key, take it out of `CF_API_KEYS` too. The members keep their campaigns, but a program with a new key begins with none.
- **Two teams on one server** have an owner each, on the campaigns of two different keys. They see nothing of each other. One email address belongs to one team. Both use the same webhook and the same accounts at Buffer, Brevo and Google Analytics, because these settings belong to the server.
- `campaign-forge members list` shows everybody on this server.

## Back up and restore

```bash
campaign-forge backup                                 # campaign-forge-<time>.zip in this folder
campaign-forge restore FILE --check                   # is the file good? Changes nothing
campaign-forge restore FILE                           # stop the server first
```

- **What is in it:** the database with campaigns, versions, brands, notes and history; the runs; and the briefs that `run` and `batch` saved. Your own files in `CF_OUTPUT_DIR` are not.
- **What is not:** settings and keys. Keep `.env` in a safe place of its own. A configured key that somebody typed into a text is replaced with `[REDACTED]`. Nobody is signed in after a restore, and the members of a team have no password: make a link for an owner with `campaign-forge members link`, who then makes the others.
- **Campaigns of an API key** can be opened only with the same key in `CF_API_KEYS`.
- A backup can be made while the server runs. It shows the database at one moment, and it is read again before the command says that it is done.
- A restore first checks every file against its hash, and the database as a whole. It refuses a damaged file, and one from a newer version.
- **A restore never deletes anything.** If there is data, it stops. With `--replace`, the present data is renamed to `<name>.replaced-<time>` beside the new data. Delete it yourself when you no longer need it.
- The file is not encrypted, and it has all your campaigns: keep it where only you can read it.

In Docker:

```bash
docker compose exec api campaign-forge backup /data/backup.zip
docker compose cp api:/data/backup.zip .
docker compose exec api rm /data/backup.zip

docker compose stop api                               # to restore
docker compose cp backup.zip api:/data/backup.zip
docker compose run --rm --user root api chown forge /data/backup.zip
docker compose run --rm api campaign-forge restore /data/backup.zip --replace
docker compose start api
```

## A package with the app

`pip wheel --no-deps .` makes a package from the source. It contains the campaign app if you built it before; without a build, `campaign-forge serve` says what is missing, and the API works without it.

## Behind a proxy

The server speaks plain HTTP. For other people, put a proxy with a certificate in front of it. The proxy has three duties:

1. **Say who the client is.** It sets `X-Forwarded-For` and `X-Forwarded-Proto`, and replaces or extends what the client sent. Caddy does so by itself; nginx needs the lines below.
2. **Be believed.** Set the environment variable `FORWARDED_ALLOW_IPS` to the address that the proxy has for the server. It is a list of addresses or networks; without it only `127.0.0.1` is believed.
   - Proxy and server on one machine, no container: nothing to set.
   - The server in the container, the proxy on the host: the container sees the gateway of Docker's network, so `FORWARDED_ALLOW_IPS=172.16.0.0/12` in `.env`. This is safe because Compose opens the port on `127.0.0.1` only.
   - Started without Docker, the server does not take this variable from `.env`: set it in the environment.
   - Not `*`: then the server believes the first address in the header, which a client can make up.
3. **Insist on HTTPS.** It redirects HTTP, and sends `Strict-Transport-Security`. The server does not send it, because the header binds the whole host name for months, other programs under that name included.

```
# Caddyfile
campaigns.example.com {
    header Strict-Transport-Security "max-age=31536000"
    reverse_proxy 127.0.0.1:8000
}
```

```nginx
# nginx, in the server block with the certificate
add_header Strict-Transport-Security "max-age=31536000" always;
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

If the log says that a proxy is not in `FORWARDED_ALLOW_IPS`, all its clients count as one: ten wrong keys, or twenty attempts to sign in, from one of them lock out everybody for a minute. The campaign app needs a host name of its own; it does not work below a path such as `/campaigns/`.

## Webhook

The server can hand approved texts to another program, such as a CMS or n8n. It is off until `CF_WEBHOOK_URL` and `CF_WEBHOOK_SECRET` are set: [WEBHOOK.md](WEBHOOK.md). Every tenant of the server uses the same one, so turn it on only if all of them may.

## Buffer and Brevo

With `CF_BUFFER_API_KEY` and `CF_BREVO_API_KEY`, people can hand approved posts to Buffer and approved emails to Brevo, as drafts or, for a post, scheduled for its day: [CONNECTORS.md](CONNECTORS.md). Every tenant of the server uses the same two accounts, so set a key only if all of them may. The server needs a way out to `api.buffer.com` and `api.brevo.com`, and it connects directly, not through a proxy. Brevo has to allow its address, and asks again when the address changes. Both keys end on a day that you choose when you make them. The page Results can ask both how the posts and emails did, within [limits for all tenants](FREE_TIER_POLICY.md#requests-for-results).

## Google Analytics

The server can read the visits of tagged links from one Google Analytics property. It is off until `CF_GA4_PROPERTY_ID` and `CF_GA4_KEY_FILE` are set: [RESULTS.md](RESULTS.md#google-analytics). Every tenant of the server uses the same property.

In Docker, the key file has to be in the container, readable for the user with the id 10001. Put this into `compose.override.yaml`, and `CF_GA4_KEY_FILE=/run/analytics-reader.json` into `.env`:

```yaml
services:
  api:
    volumes:
      - /home/me/keys/analytics-reader.json:/run/analytics-reader.json:ro
```

## The preview on a static host

The preview is the campaign app with a recorded sample campaign and no server ([ADR-068](DECISIONS.md)). It is only files, so it does not sleep and keeps no data. It is public at https://syed-waleed-ahmed.github.io/Campaign-Forge/, and shows the state of its last publication: start the workflow again after each release.

- `npm run preview:build` in `web/` writes the files to `web/preview/dist`. They work only below the path that they were built for: `/Campaign-Forge/`, or the value of `PREVIEW_BASE`, with a slash at both ends.
- The host has to answer an unknown address with `404.html`, as GitHub Pages does. The app opens the right page from there.
- The content security policy is in the page itself, because GitHub Pages sends no headers of ours. It allows scripts, styles, fonts and pictures from its own address, and no request for data. A page cannot forbid in this way that other sites show it in a frame.
- **GitHub Pages:** the source in the settings of the repository is "GitHub Actions"; in a fork, set it once. Then start the workflow **Publish the preview** by hand. Nothing else starts it.

## Logs

Logs go to stderr, and secrets are redacted in all of them, also in tracebacks and in the error log of uvicorn. `CF_LOG_FORMAT=json` writes one JSON object per line for a log collector, and adds two things that would be noise for a person: a line for each request below `/api/` and one for each event of a run.

```json
{"timestamp": "2026-12-29T10:15:02.114+00:00", "level": "INFO", "logger": "campaign_forge.run", "message": "run-5d1e0c9a7b42: copywriter: groq/openai/gpt-oss-120b in 2.9 s", "request_id": "9f1c2b7e4a5d4c0e8b3a6d2f1e7c5a90", "run_id": "run-5d1e0c9a7b42", "step_id": "copy", "event": "llm_call_finished", "gen_ai.operation.name": "chat", "gen_ai.provider.name": "groq", "gen_ai.response.model": "openai/gpt-oss-120b", "gen_ai.agent.id": "copywriter", "gen_ai.usage.input_tokens": 1412, "gen_ai.usage.output_tokens": 388, "duration_s": 2.9, "retries": 0}
```

- `request_id` is the `X-Request-ID` of the answer. Every line of a run has the id of the request that started the run, also after that request was answered. A run that goes on after an approval or a resume has the id of that request from then on.
- The webhook, and Buffer and Brevo, send from threads that belong to no request. Their lines name the delivery by the id that the API gives it. What Buffer or Brevo said is not in them, because it can quote a text.
- A failed step, a fallback to another provider and other problems of a run have the level `WARNING`.
- `duration_s` of a model call includes its retries. A value that the provider did not report is left out.
- Prompts, answers and briefs are in no line. The message of an error can quote what a provider answered.
- Nothing is sent anywhere. Collect the lines with the tool you already use.

## Load

One process with SQLite is meant for a person or a small team. On a desktop computer that was also busy with other work:

- 8 people who read, 2 who write and generate, and a second program that writes into the same database get at least 102 answers per second, from an account with 1,000 campaigns (the limit). Half of the lists of 50 campaigns come within 18 ms, and 95% within 74 ms.
- Reading does not wait for a write. A save that gets no turn within about 10 seconds fails with a message that says so.
- Two servers can share one database file on the same computer. Each has its own limits for requests and runs.
- The page of the results gets slower with the rows that were imported: about 0.7 seconds for 90,000 rows. For a year of five channels and ten texts (18,250 rows) it is about an eighth of a second.

[BENCHMARKS.md](BENCHMARKS.md#speed-of-the-server) has all numbers. `scripts/load_test.py` and `scripts/load_pages.py` measure the same on your machine.

## Secrets checklist

- [ ] `.env` and `.streamlit/secrets.toml` are git-ignored. Never commit either.
- [ ] Use a free-tier key with no card attached. `CF_FREE_ONLY` (on by default) refuses providers that are not free-tier eligible.
- [ ] Keys appear only as "set" or "not set": in the settings of the campaign app, on Settings and Health in the Streamlit app, and in `/api/v1/providers`.
- [ ] Rotate a key that was ever pasted into an issue, a log or a screenshot.
