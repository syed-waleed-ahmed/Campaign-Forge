# Deployment

Campaign Forge is one Python program. It serves the campaign app and the HTTP API, and keeps its data in one
SQLite file. It runs on your computer, in a container, or on a server for a small team. No paid service is
needed.

Contents:

- [Choose a setup](#choose-a-setup)
- [Your machine](#your-machine)
- [Docker](#docker)
- [A team](#a-team)
- [Behind a proxy](#behind-a-proxy)
- [Online from your computer](#online-from-your-computer)
- [Back up and restore](#back-up-and-restore)
- [Update](#update)
- [Connected services](#connected-services)
- [The preview on a static host](#the-preview-on-a-static-host)
- [Logs](#logs)
- [Load](#load)
- [Secrets checklist](#secrets-checklist)

## Choose a setup

| You want | Use | Who can reach it |
| --- | --- | --- |
| To work alone | [`campaign-forge serve`](#your-machine), or only the command line | This computer |
| A container | [Docker Compose](#docker) | This computer, until you add a proxy |
| A team on a server | `python -m campaign_forge.api` or Docker, [behind a proxy](#behind-a-proxy), with [members](#a-team) | Everybody with the address and a password |
| A team without a server | The same, with [Tailscale Funnel](#online-from-your-computer) | Everybody with the address and a password |

```mermaid
flowchart LR
    B["Browser or program"] -->|HTTPS| P["Proxy with a certificate,<br/>or Tailscale Funnel"]
    P -->|"HTTP, port 8000"| S["Campaign Forge:<br/>campaign app and HTTP API"]
    S --> D[("SQLite file<br/>CF_MEMORY_DB")]
    S --> M["Model provider<br/>and research tools"]
    S -.->|"if you connect them"| O["Webhook, Buffer, Brevo,<br/>Google Analytics"]
```

CI runs the tests on Python 3.11, 3.12 and 3.13, tests the campaign app in a browser, and builds and starts the
Docker image. The free hosting options and their limits are in the
[free-tier policy](FREE_TIER_POLICY.md#hosting).

## Your machine

You need Python 3.11 or newer, and [Node.js](https://nodejs.org/) 22.22 or newer to build the campaign app. The
command line works without Node.js.

1. Install the package:

   ```bash
   git clone https://github.com/syed-waleed-ahmed/Campaign-Forge.git
   cd Campaign-Forge
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -e ".[api]"
   cp .env.example .env
   ```

2. Put the key of one provider into `.env` ([provider keys](CONFIGURATION.md#provider-keys)). To try it without a
   key, set `CF_PROVIDER=fake` there; the texts are then simulated and labelled as such.

3. Build the campaign app and start it:

   ```bash
   cd web && npm ci && npm run build && cd ..
   campaign-forge serve
   ```

4. Open the link that the command prints. It works once, and the browser stays signed in for a week.

`campaign-forge serve` is for one person. It listens on 127.0.0.1 only, on port 8000 unless you add `--port`, and
uses the same campaigns, brands and runs as the command line. To run one workflow without the app:

```bash
campaign-forge execute full-campaign --brief brief.json
```

**A package with the app.** `pip wheel --no-deps .` makes a package from the source. It contains the campaign app
if you built the app before. Without a build, `campaign-forge serve` says what is missing, and the API works.

## Docker

The image holds the campaign app and the HTTP API. The app is built inside, so your machine needs only Docker.

```bash
CF_API_KEYS=change-me-0123456789 docker compose up --build
```

Use a long random key instead of the example. Then open http://127.0.0.1:8000 and sign in with it, or call the
API:

```bash
curl -H "X-API-Key: change-me-0123456789" http://127.0.0.1:8000/api/v1/system/status
```

- **Settings** come from `.env` when the file exists, provider keys included. The image
  [changes the storage defaults](CONFIGURATION.md#the-docker-image).
- **Data** is on the volume `forge-data`, mounted at `/data`. [Back it up](#back-up-and-restore).
- **The port** is published on `127.0.0.1` only. Put a [proxy](#behind-a-proxy) in front before other people use it.
- **The container** runs as a user without special rights (id 10001) and has a health check on `/health`.

## A team

Several people can work on the same campaigns, each with a password and a role
([ADR-073](decisions/0073-team-workspace-and-roles.md)).

| Role | Can |
| --- | --- |
| Viewer | Read everything and download it |
| Editor | Also write, generate, import and ask the assistant |
| Approver | Also approve texts, change the status of a campaign, and send texts to the webhook, Buffer and Brevo |
| Owner | Also delete campaigns and records of runs for good, and manage the members |

1. **Run the server** where everybody can reach it: `python -m campaign_forge.api` or [Docker](#docker), behind a
   [proxy with a certificate](#behind-a-proxy) or [Tailscale Funnel](#online-from-your-computer). Members need no
   API key. `CF_API_KEYS` is for programs; Compose asks for one in any case.

2. **Make the first owner** on that computer, with the address that people will open:

   ```bash
   campaign-forge members add-owner "Ada Rossi" ada@example.com --address https://campaigns.example.com
   ```

   In Docker, begin the command with `docker compose exec api`. It prints a link. Ada opens it and chooses a
   password of at least 15 characters. She sees the campaigns that are already there.

3. **Invite the others** in **Settings**, **Members**. For each person the app shows a link that works once and for
   three days. The app sends no email: pass the link on yourself, to this person only.

Whose campaigns the first owner gets: `--key 1` means those of the first key in `CF_API_KEYS`, so that a program
with this key works on the same ones, and `--key 0` those of this computer. Without `--key`, the command takes the
ones that are there, and asks you to say which if there are several.

| Later | What to do |
| --- | --- |
| Somebody forgot the password, or used up the attempts to sign in | An owner makes a new link in **Settings**, **Members**. For the only owner: `campaign-forge members link ada@example.com --address ...` |
| Somebody leaves | Remove the member. All browsers of this person are signed out at once, and the history keeps the name. If the person knew an API key, take it out of `CF_API_KEYS` too. The members keep their campaigns; a program with a new key begins with none |
| You want to see everybody | `campaign-forge members list` |

Two teams on one server have an owner each, on the campaigns of two different keys. They see nothing of each
other, but they share the [connected services](#connected-services). One email address belongs to one team, and a
team has at most 50 members. The rules for passwords and links are in the [security model](SECURITY.md).

## Behind a proxy

The server speaks plain HTTP. For other people, put a proxy with a certificate in front of it. The proxy has three
duties:

1. **Say who the client is.** It sets `X-Forwarded-For` and `X-Forwarded-Proto`, and replaces or extends what the
   client sent. Caddy does so by itself; nginx needs the lines below.
2. **Be believed.** Set the environment variable `FORWARDED_ALLOW_IPS` to the address that the proxy has for the
   server, as a list of addresses or networks. Without it, only `127.0.0.1` is believed.
   - Proxy and server on one machine, no container: nothing to set.
   - Server in the container, proxy on the host: the container sees the gateway of Docker's network, so put
     `FORWARDED_ALLOW_IPS=172.16.0.0/12` into `.env`. This is safe because Compose opens the port on `127.0.0.1`
     only.
   - Without Docker, the server does not take this variable from `.env`: set it in the environment.
   - Never use `*`: the server would then believe the first address in the header, which a client can make up.
3. **Insist on HTTPS.** It redirects HTTP and sends `Strict-Transport-Security`. The server leaves this header to
   the proxy, because it binds the whole host name for months, other programs under that name included. For a proxy
   that cannot add a header, `CF_API_HSTS_SECONDS` makes the server send it, on answers to requests that came over
   HTTPS.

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

- **If the log says that a proxy is not in `FORWARDED_ALLOW_IPS`,** all its clients count as one. Ten wrong keys, or
  twenty attempts to sign in, from one of them then lock out everybody for a minute.
- The limits count an IPv4 address as it is, and an IPv6 address by its /64 network, because a client chooses the
  other half of that address itself.
- The campaign app needs a host name of its own. It does not work below a path such as `/campaigns/`.

## Online from your computer

[Tailscale Funnel](https://tailscale.com/kb/1223/funnel) gives a program on your computer a public HTTPS address,
without a server, a domain or an open port. Every plan of Tailscale has it. The free Personal plan is for
non-commercial use only. TLS ends on your computer, so the address answers only while the computer is on.

This setup was tested on 2026-12-31 with Campaign Forge 3.0.0 and Tailscale 1.106.6 on Windows, with requests from
outside and a sign-in from a phone in another network ([ADR-078](decisions/0078-tailscale-funnel.md)).

### Before you turn it on

- **The name becomes public, and stays so.** Funnel needs an HTTPS certificate, and every certificate is written to
  a public log with the name of the device in it. Give the device a name that says nothing private.
- **Strangers come at once.** In the test, about 225 requests from scanners arrived in the first minutes after the
  certificate, for files such as `/.env` and `/.git/config`. Campaign Forge answers such addresses with 404.
- **The passwords of the members are the only door.** Whoever signs in sees every campaign of the team, and their
  model calls use the provider keys of this computer. Leave `CF_API_KEYS` unset unless a program needs a key.

### Turn it on

1. Install Tailscale, sign in, and name the device. The address will be `https://campaigns.<tailnet>.ts.net`:

   ```bash
   tailscale set --hostname=campaigns
   ```

2. Put `CF_API_HSTS_SECONDS=31536000` into `.env`, start the server, and make the first owner as for
   [a team](#a-team). The server keeps listening on 127.0.0.1: Funnel reaches it there.

   ```bash
   python -m campaign_forge.api
   campaign-forge members add-owner "Ada Rossi" ada@example.com --address https://campaigns.<tailnet>.ts.net
   ```

3. Open the funnel. The first time, the command prints a link to a page of Tailscale that turns on HTTPS
   certificates and Funnel for your tailnet.

   ```bash
   tailscale funnel 8000          # until you stop it with Ctrl+C
   tailscale funnel --bg 8000     # stays, also after the computer starts again
   tailscale funnel status
   tailscale funnel reset         # closes it
   ```

   With `--bg`, the funnel comes back after a restart, but the server does not: start it again yourself.

### What Funnel does and does not do

Of the [three duties of a proxy](#behind-a-proxy), as measured in the test:

| Duty | Funnel |
| --- | --- |
| Say who the client is | It sets `X-Forwarded-For` to the one address of the client and `X-Forwarded-Proto` to `https`. What a client sends under these names is replaced |
| Be believed | It connects from 127.0.0.1, which the server believes. Nothing to set |
| Insist on HTTPS | It answers plain HTTP with a redirect, and accepts TLS 1.2 and 1.3 only. It cannot add `Strict-Transport-Security`, which is what `CF_API_HSTS_SECONDS` is for |

- **`CF_API_HSTS_SECONDS` binds the name.** A browser that has seen the header uses only HTTPS for this name for that
  long. Leave the setting out if you serve another program under the same name over plain HTTP.
- **The limits count the real client,** also if it makes up another `X-Forwarded-For` for each attempt to sign in.
- **Funnel has limits.** It is in beta, listens on the ports 443, 8443 and 10000 only, and has a bandwidth limit for
  which Tailscale gives no number. One request took 0.5 to 1.1 seconds in the test.
- **Keep Tailscale up to date.** It is the program that faces the internet here.
- **For people in your tailnet only,** `tailscale serve 8000` gives the same address to the devices that are signed in
  to your tailnet, and to nobody else.

## Back up and restore

```bash
campaign-forge backup                   # writes campaign-forge-<time>.zip into this folder
campaign-forge restore FILE --check     # is the file good? Changes nothing
campaign-forge restore FILE             # stop the server first
```

| In the backup | Not in the backup |
| --- | --- |
| The database with campaigns, versions, brands, results, notes and history; the runs; the briefs that `run` and `batch` saved | Settings and keys: keep `.env` in a safe place of its own. Other files in `CF_OUTPUT_DIR` |
| The members of a team, without their passwords | Open sessions: nobody is signed in after a restore |

- **A backup can be made while the server runs.** It shows the database at one moment, and it is read again before
  the command says that it is done. A file is never overwritten.
- **It is not encrypted** and has all your campaigns: keep it where only you can read it. A configured key that
  somebody typed into a text is replaced with `[REDACTED]`.
- **A restore checks first.** It compares every file with its hash and reads the database as a whole. It refuses a
  damaged file, and one from a newer version.
- **A restore never deletes anything.** If there is data, it stops. With `--replace`, the present data is renamed to
  `<name>.replaced-<time>` beside the new data. Delete it yourself when you do not need it.
- **After a restore of a team,** make a link for an owner with `campaign-forge members link`. The owner then makes
  the others.
- **Campaigns of an API key** can be opened only with the same key in `CF_API_KEYS`.

In Docker:

```bash
docker compose exec api campaign-forge backup /data/backup.zip
docker compose cp api:/data/backup.zip .
docker compose exec api rm /data/backup.zip
```

To restore there:

```bash
docker compose stop api
docker compose cp backup.zip api:/data/backup.zip
docker compose run --rm --user root api chown forge /data/backup.zip
docker compose run --rm api campaign-forge restore /data/backup.zip --replace
docker compose start api
```

## Update

1. [Make a backup](#back-up-and-restore) and stop the server.
2. Get the new version and install it:

   ```bash
   git pull
   pip install -e ".[api]"
   cd web && npm ci && npm run build && cd ..
   ```

   In Docker: `git pull`, then start Compose again with `--build`.
3. Start the server. If the new version adds tables to the database, it first writes a copy next to the file, named
   `campaign_forge.db.v<number>-<time>.bak`.

An older version refuses a database that a newer one has changed. To go back, use the copy or the backup.

## Connected services

All of them are off until you set them up, and all of them belong to the server: every tenant uses the same
webhook, accounts and property. Connect one only if all of them may use it.

| Service | Guide | What the server needs |
| --- | --- | --- |
| Webhook for approved texts | [WEBHOOK.md](WEBHOOK.md) | A direct way out to the receiver |
| Buffer for posts, Brevo for emails | [CONNECTORS.md](CONNECTORS.md) | A direct way out to `api.buffer.com` and `api.brevo.com`. Brevo has to allow the address of the server, and asks again when it changes |
| Google Analytics for visits | [RESULTS.md](RESULTS.md#google-analytics) | The extra `google`, which the Docker image has, and the key file |

The webhook, Buffer and Brevo are not reached through a proxy, even if the environment names one.

**The Google key file in Docker** has to be in the container, readable for the user with the id 10001. Put this into
`compose.override.yaml`, and `CF_GA4_KEY_FILE=/run/analytics-reader.json` into `.env`:

```yaml
services:
  api:
    volumes:
      - /home/me/keys/analytics-reader.json:/run/analytics-reader.json:ro
```

## The preview on a static host

The preview is the campaign app with a recorded sample campaign and no server
([ADR-068](decisions/0068-preview-without-a-server.md)). It is only files, so it does not sleep and keeps no data.
It is public at https://syed-waleed-ahmed.github.io/Campaign-Forge/.

- **Build.** `npm run preview:build` in `web/` writes the files to `web/preview/dist`. They work only below the path
  that they were built for: `/Campaign-Forge/`, or the value of `PREVIEW_BASE`, with a slash at both ends.
- **Host.** It has to answer an unknown address with `404.html`, as GitHub Pages does. The app opens the right page
  from there.
- **Publish on GitHub Pages.** In the settings of the repository, set the source of Pages to "GitHub Actions" once.
  Then start the workflow **Publish the preview** by hand, and again after each release. Nothing else starts it.
- **Security.** The content security policy is in the page itself, because GitHub Pages sends no headers of ours. It
  allows scripts, styles, fonts and pictures from its own address, and no request for data. A policy in a page cannot
  forbid that other sites show it in a frame.

## Logs

Logs go to stderr. Secrets are redacted in all of them, also in tracebacks and in the error log of uvicorn. Nothing
is sent anywhere: collect the lines with the tool that you already use.

`CF_LOG_FORMAT=json` writes one JSON object per line, and adds a line for each request below `/api/` and for each
event of a run:

```json
{"timestamp": "2026-12-29T10:15:02.114+00:00", "level": "INFO", "logger": "campaign_forge.run", "message": "run-5d1e0c9a7b42: copywriter: groq/openai/gpt-oss-120b in 2.9 s", "request_id": "9f1c2b7e4a5d4c0e8b3a6d2f1e7c5a90", "run_id": "run-5d1e0c9a7b42", "step_id": "copy", "event": "llm_call_finished", "gen_ai.operation.name": "chat", "gen_ai.provider.name": "groq", "gen_ai.response.model": "openai/gpt-oss-120b", "gen_ai.agent.id": "copywriter", "gen_ai.usage.input_tokens": 1412, "gen_ai.usage.output_tokens": 388, "duration_s": 2.9, "retries": 0}
```

| Field | Meaning |
| --- | --- |
| `request_id` | The `X-Request-ID` of the answer. Every line of a run has the id of the request that started it. After an approval or a resume it is the id of that request |
| `level` | `WARNING` for a failed step, a fallback to another provider and other problems of a run |
| `duration_s` | Of a model call, with its retries |
| `gen_ai.usage.*` | Left out if the provider did not report it |

- Prompts, answers and briefs are in no line. The message of an error can quote what a provider answered.
- The webhook, Buffer and Brevo send from threads that belong to no request. Their lines name the delivery by the id
  that the API gives it, and leave out what the service said, because it can quote a text.

## Load

One process with SQLite is meant for one person or a small team. On a desktop computer that was busy with other
work, with an account of 1,000 campaigns, which is the limit:

- 8 people who read, 2 who write and generate, and a second program on the same database got at least 102 answers a
  second. 95% of the lists of 50 campaigns came within 74 ms.
- Reading does not wait for a write. A save that gets no turn within about 10 seconds fails with a message.
- Two servers can share one database file on the same computer. Each has its own limits for requests and runs.

[BENCHMARKS.md](BENCHMARKS.md#speed-of-the-server) has all numbers, and `scripts/load_test.py` and
`scripts/load_pages.py` measure the same on your machine.

## Secrets checklist

- [ ] `.env` is ignored by git. Never commit it.
- [ ] Use a provider key from an account with no card attached. `CF_FREE_ONLY`, which is on by default, refuses
      providers that are not free-tier eligible, but it cannot see
      [the billing of your account](FREE_TIER_POLICY.md#what-free_only-guarantees-and-what-it-cannot).
- [ ] Choose API keys at random, with 16 characters or more.
- [ ] Keys appear only as "set" or "not set" in the campaign app and in `/api/v1/providers`. Report it if you see
      more.
- [ ] Replace a key that was ever pasted into an issue, a log or a screenshot.
- [ ] Keep backups and the Google key file where only the user of the server can read them.
