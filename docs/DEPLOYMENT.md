# Deployment

Campaign Forge runs in two places, each on free tiers only. A preview of the campaign app, which needs no server, is on [GitHub Pages](#the-preview-on-a-static-host).

| Target | What runs | How it is checked |
| --- | --- | --- |
| **Your machine** | The CLI, the campaign app, the evaluation harness | CI runs the tests on Python 3.11-3.13, and the campaign app in a browser |
| **Docker** | The campaign app and the HTTP API, with SQLite on a volume | CI builds the image, starts it, and calls the app and the API on every push |

The hosting choices and their limits were checked against each provider's own documentation ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md#hosting)). The architecture is in [ARCHITECTURE.md](ARCHITECTURE.md#deployment).

```mermaid
flowchart LR
    GH["GitHub repository<br/>branch main"] --> CI["GitHub Actions<br/>lint, types, tests, evals,<br/>the campaign app in a browser,<br/>Docker smoke test, audits"]
    CI -.->|"started by hand"| PREV["GitHub Pages<br/>preview of the campaign app"]
    DEV["Your machine"] --> CLI["CLI and<br/>campaign app"]
    DEV --> DOCKER["Docker: campaign app,<br/>FastAPI and SQLite<br/>127.0.0.1:8000"]
```

## Your machine

```bash
git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
cd Campaign-Forge
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[api]"
cp .env.example .env                                  # add a provider's key for live runs
```

| Command | What you get |
| --- | --- |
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

Live benchmarks run with `campaign-forge bench ...`. The quota is then your own.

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
| Owner | also delete campaigns and records of runs for good, and manage the members |

1. **Run the server** where everybody can reach it: `python -m campaign_forge.api`, or [Docker](#docker), behind a [proxy with a certificate](#behind-a-proxy). Without a server and a domain of your own, [Tailscale Funnel](#online-from-your-computer) gives your computer a public address. `campaign-forge serve` is for one person on one computer. The members need no API key. `CF_API_KEYS` is for programs, and Compose asks for one in any case: choose a long one.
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
3. **Insist on HTTPS.** It redirects HTTP, and sends `Strict-Transport-Security`. The server does not send it by itself, because the header binds the whole host name for months, other programs under that name included. For a proxy that cannot add a header, `CF_API_HSTS_SECONDS` makes the server send it, on answers to requests that came over HTTPS.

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

If the log says that a proxy is not in `FORWARDED_ALLOW_IPS`, all its clients count as one: ten wrong keys, or twenty attempts to sign in, from one of them lock out everybody for a minute. The limits count an IPv4 address as it is, and an IPv6 address by its /64 network, because a client chooses the other half of that address itself. The campaign app needs a host name of its own; it does not work below a path such as `/campaigns/`.

## Online from your computer

[Tailscale Funnel](https://tailscale.com/kb/1223/funnel) gives a program on your computer a public HTTPS address, without a server, a domain or an open port of your own. It is in every plan of Tailscale, also the free Personal plan, which is for non-commercial use only. TLS ends on your computer, so the address answers only while the computer is on and connected.

This was checked on 2026-12-31 with Campaign Forge 3.0.0 and Tailscale 1.106.6 on Windows: requests from outside, and a sign-in from a phone in another network ([ADR-078](DECISIONS.md)).

**Before you turn it on.**

- **The name becomes public, and stays so.** Funnel needs an HTTPS certificate, and every certificate is written to a public log with the name of the device in it. Give the device a name that says nothing private first.
- **Strangers come at once.** In the test, about 225 requests from scanners arrived in the first minutes after the certificate, for files such as `/.env` and `/.git/config`. Campaign Forge answers such addresses with 404.
- **The passwords of the members are the only door.** Whoever signs in sees every campaign of the team, and their model calls use the provider keys of this computer. Leave `CF_API_KEYS` unset unless a program needs a key, and then choose a long random one.

1. **Install Tailscale**, sign in, and name the device:

   ```bash
   tailscale set --hostname=campaigns             # the address will be https://campaigns.<tailnet>.ts.net
   ```

2. **Start the server** as for [a team](#a-team), with `CF_API_HSTS_SECONDS=31536000` in `.env`. It keeps listening on 127.0.0.1: Funnel reaches it there.

   ```bash
   python -m campaign_forge.api
   campaign-forge members add-owner "Ada Rossi" ada@example.com --address https://campaigns.<tailnet>.ts.net
   ```

3. **Open the funnel.** The first time, the command prints a link to a page of Tailscale that turns on HTTPS certificates and Funnel for your tailnet.

   ```bash
   tailscale funnel 8000                          # until you stop it with Ctrl+C
   tailscale funnel --bg 8000                     # stays, also after the computer starts again
   tailscale funnel status
   tailscale funnel reset                         # closes it
   ```

   With `--bg`, the funnel comes back after a restart, but the server does not: start it again yourself.

What Funnel does of the [three duties of a proxy](#behind-a-proxy), as measured:

| Duty | Funnel |
| --- | --- |
| Say who the client is | It sets `X-Forwarded-For` to the one address of the client and `X-Forwarded-Proto` to `https`. What a client sends under these names is replaced. |
| Be believed | It connects from 127.0.0.1 on the same computer, which the server believes. Nothing to set. |
| Insist on HTTPS | It answers plain HTTP with a redirect, and accepts TLS 1.2 and 1.3 only. It sends no `Strict-Transport-Security` and cannot add a header, which is what `CF_API_HSTS_SECONDS` is for. |

- **`CF_API_HSTS_SECONDS` binds the name.** A browser that has seen the header uses only HTTPS for this name, for as many seconds as you set. That holds for another program under the same name too, such as one that you serve inside the tailnet over plain HTTP. Leave the setting out if you have one.
- **The limits count the real client.** Of 22 attempts to sign in from one address, each with another made-up `X-Forwarded-For`, the last two got 429. Because Funnel says that the request came over HTTPS, the cookie of a member is `Secure`.
- **A client still chooses `Host` and `X-Real-IP`**: Funnel passes them on. Campaign Forge reads neither. The link for a member has the address of `--address`, or the address in the browser of the owner who invites.
- **What Funnel limits.** It listens on the ports 443, 8443 and 10000 only. Its traffic has a bandwidth limit, for which Tailscale gives no number. It is in beta. One request took 0.5 to 1.1 seconds in the test, so the app feels slower than on a server.
- **Keep Tailscale up to date.** It is the program that faces the internet here.
- **For people in your tailnet only:** `tailscale serve 8000` gives the same address to the devices that are signed in to your tailnet, and to nobody else. No stranger reaches the server then.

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

- [ ] `.env` is git-ignored. Never commit it.
- [ ] Use a free-tier key with no card attached. `CF_FREE_ONLY` (on by default) refuses providers that are not free-tier eligible.
- [ ] Keys appear only as "set" or "not set": in the settings of the campaign app and in `/api/v1/providers`.
- [ ] Rotate a key that was ever pasted into an issue, a log or a screenshot.
