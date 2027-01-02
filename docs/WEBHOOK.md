# Webhook for approved texts

Campaign Forge can hand a text that you approved to another program: your CMS, an automation in n8n, or a script of
your own. It sends the text as a signed HTTPS request ([ADR-064](decisions/0064-signed-webhook.md)) and publishes
nothing itself. Single posts and emails can also go to [Buffer and Brevo](CONNECTORS.md) without a receiver of your
own.

Contents:

- [Set it up](#set-it-up)
- [What is sent](#what-is-sent)
- [Check that a message is genuine](#check-that-a-message-is-genuine)
- [When something fails](#when-something-fails)
- [n8n](#n8n)

## Set it up

1. Make a secret. The receiver needs the same one:

   ```bash
   python -c "import base64, secrets; print('whsec_' + base64.b64encode(secrets.token_bytes(32)).decode())"
   ```

2. Put both values into the environment of the server, or into `.env`, and start the server again:

   ```bash
   CF_WEBHOOK_URL=https://hooks.example.com/campaign-forge
   CF_WEBHOOK_SECRET=whsec_...
   ```

3. Approve a text and choose **Send version N**. The page **Deliveries** shows what became of it (**Settings**, **All
   deliveries**). The history of the campaign says when a text was delivered or given up.

The [configuration](CONFIGURATION.md#webhook) has all settings.

- **One webhook per server.** Everyone with an API key of this server, and every team on it, sends to the same address.
- **A receiver in your own network** has to be named in `CF_WEBHOOK_PRIVATE_HOSTS`, for example `n8n.lan`. It still
  needs HTTPS. Only a receiver on the same computer may use `http://localhost`, and `localhost` has to be named too.
- **The server connects directly,** not through a proxy.
- **With `CF_WEBHOOK_ON_APPROVAL=true`** an approval is also the order to send. Leave it off if somebody still looks at
  the whole campaign after its texts are approved.

## What is sent

```http
POST /campaign-forge HTTP/1.1
Content-Type: application/json
User-Agent: CampaignForge-Webhook
webhook-id: msg_0b7c1f0e5d6a4f1c9c1f5a8e2d3b4c5d
webhook-timestamp: 1798538400
webhook-signature: v1,...
```

```json
{
  "type": "text.approved",
  "timestamp": "2026-12-29T09:00:00+00:00",
  "data": {
    "campaign_id": "cmp-1f2e3d4c5b6a",
    "campaign_name": "Summer launch",
    "content_id": "itm-6a5b4c3d2e1f",
    "kind": "content.email_sequence@1",
    "title": "Email sequence",
    "version": 3,
    "language": "it",
    "simulated": false,
    "content": {"name": "...", "emails": ["..."]},
    "markdown": "..."
  }
}
```

| Field | Meaning |
| --- | --- |
| `webhook-id` (header) | The id of the delivery. A repeated attempt has the same one |
| `webhook-timestamp` (header) | The time of the attempt, in seconds since 1970 |
| `timestamp` | The time of the approval |
| `kind` | The kind of the text, such as `content.ads@1` or `content.social@1` |
| `language` | The language that the brief asks for, such as `it` or `pt-BR`, or `null` if it names none |
| `simulated` | `true` if the offline demo wrote the text. Never publish one |
| `content` | The fields of the text, as `data` in the [HTTP API](API.md) |
| `markdown` | The same text for reading |

## Check that a message is genuine

The messages follow the [Standard Webhooks](https://www.standardwebhooks.com/) specification, so its libraries can
check them. By hand:

1. Take the body as it came, before anything parses it.
2. Refuse a `webhook-timestamp` that is more than five minutes away from your clock.
3. Decode the part of the secret after `whsec_` from base64. That is the key.
4. Compute HMAC-SHA256 over `<webhook-id>.<webhook-timestamp>.<body>` and encode it in base64. Compare it with the part
   of `webhook-signature` after `v1,`, in a way that takes the same time for every input. The header can have several
   signatures with a space between them.
5. Keep the `webhook-id`. If it comes again, answer with success and do nothing: your first answer got lost.

[`examples/webhook_receiver.py`](../examples/webhook_receiver.py) does this with the standard library of Python only.
To try it on one computer, start it with `python examples/webhook_receiver.py 9000` and the secret in
`CF_WEBHOOK_SECRET`, and give the server these settings:

```bash
CF_WEBHOOK_URL=http://localhost:9000
CF_WEBHOOK_PRIVATE_HOSTS=localhost
```

## When something fails

| What happens | What the server does |
| --- | --- |
| Success (2xx) | The text is delivered |
| No connection, no answer within 10 seconds, or HTTP 408, 425, 429 or 5xx | It tries again after 15 seconds, 2 minutes, 10 minutes, 1 hour and 5 hours. Then the delivery has failed |
| Any other answer, or a redirect | The delivery has failed. A redirect is not followed |
| The host has a private address or another port than 80 and 443, and is not in `CF_WEBHOOK_PRIVATE_HOSTS` | Nothing is sent, and the delivery has failed |
| The approval was taken back, or the brief or the brand has changed since it was given | Nothing is sent, because the text can have an old price. If it is right, choose **Approve version N** on its page, and send it |
| The server was stopped | It goes on after the next start. What waited for more than a day is not sent |

- **Send again** on the page **Deliveries**, or `POST /api/v2/webhook/deliveries/{id}/repeat`, starts anew. A failed
  delivery keeps its `webhook-id`. One that was delivered gets a new one, so that the receiver does not take it for a
  repeat.
- **After you [restore a backup](DEPLOYMENT.md#back-up-and-restore),** the server sends what was waiting in it, with the
  same ids, if that is less than a day old. On a second computer, leave `CF_WEBHOOK_URL` unset if you do not want this.
- **Archive and delete.** The archive only hides a campaign, so what waits is still sent. Deleting a campaign deletes
  what waits too.
- **Every version is sent as it was approved.** A newer version has to be approved and sent on its own.
- **The page Deliveries** has the last 1,000 deliveries to the webhook of each API key or team, and in a team who sent
  each one. It shows only the host of the address, because the path often holds a token, and never the secret.

## n8n

[`examples/n8n_webhook.json`](../examples/n8n_webhook.json) is a workflow for import. It checks each message, answers
Campaign Forge, leaves out repeats and passes on the text. It needs no setting on the server of n8n, and no
credentials.

1. Open a new workflow in n8n and choose **Import**, **From file** in its menu.
2. Open the node **Check the signature** and put your `CF_WEBHOOK_SECRET` into the constant `secret` at the beginning of
   its code. Whoever can open or export the workflow can read it there.
3. Connect your own nodes to the first output of **Leave out repeats**, which is named **Kept**.
4. Publish the workflow. The node **Webhook** shows its **Production URL**: that is your `CF_WEBHOOK_URL`. The test
   address works only while the editor waits for a message.

If n8n runs on the same computer as Campaign Forge, the settings are:

```bash
CF_WEBHOOK_URL=http://localhost:5678/webhook/campaign-forge
CF_WEBHOOK_PRIVATE_HOSTS=localhost
```

n8n answers after the check, so the page **Deliveries** says what became of the message:

| Campaign Forge shows | What it means |
| --- | --- |
| Delivered (HTTP 204) | The message is genuine and n8n has it. What your own nodes did with it is in the executions of n8n. If one of them failed, choose **Send again** |
| HTTP 401 | n8n refused it: the secret there is another one, or the two clocks are more than five minutes apart. Correct that and choose **Send again**. n8n lists such an execution as succeeded |
| HTTP 404 | The workflow is not published, or n8n is still starting. Choose **Send again** when it is ready |
| No connection | n8n is not running. The server tries again by itself |

### Pass a text on

Each item after **Leave out repeats** has the fields of `data` [above](#what-is-sent). In the node of the next program,
use them as expressions, such as `{{ $json.title }}`, `{{ $json.markdown }}` or
`{{ $json.content.emails[0].subject }}`.

- Every kind of text comes to the same address. Put an If or Switch node first that looks at `{{ $json.kind }}`, and
  stops an item whose `simulated` is true.
- **A CRM such as HubSpot:** n8n has a node for it. With the resource **Engagement** it can create a task or an email
  with a subject and a text. You sign in to HubSpot in n8n, so Campaign Forge never sees that account.

This part is not tested, because it needs an account at the other program. The names come from the node in n8n.

### A workflow of your own

- **Turn on Raw Body** in the node **Webhook**. The bytes to check are then in the binary field `data`, which a Code
  node reads with `await this.helpers.getBinaryDataBuffer(0, 'data')`. The field `body` is parsed already.
- **Compute the signature in plain JavaScript,** as the example does. A Code node has no `crypto`, unless the server of
  n8n has `NODE_FUNCTION_ALLOW_BUILTIN=crypto`. The Crypto node takes its key as text, and this key is bytes.
- **Set Respond to Using 'Respond to Webhook' Node.** With **Immediately**, n8n answers with success before the check,
  and Campaign Forge shows a refused message as delivered.

### What was tested

Tested on 2026-12-30 with n8n 2.49.9 from npm, Node.js 24.24.0 and Windows 11, with the default task runner and
database, on one computer:

- Three approved texts arrived with every field unchanged, one of them with umlauts, Japanese and an emoji.
- A wrong secret, a changed body, another id, a missing signature and a message that was ten minutes old were refused
  with 401. After the secret was corrected, **Send again** delivered the text with the same id.
- A second message with the same id was answered with 204 and left out.
- While n8n was stopped, two attempts failed. The third one, two minutes later, delivered the text.
- While n8n started, it answered 404, once for more than a minute. Such an answer ends the delivery, so look at the page
  **Deliveries** after a restart of n8n.

The import and the publishing were done with the command line of n8n (`import:workflow`, `publish:workflow`), not in the
editor. n8n Cloud, Docker, the queue mode of n8n and HTTPS were not tested.
