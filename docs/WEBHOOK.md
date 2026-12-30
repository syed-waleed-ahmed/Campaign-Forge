# Webhook for approved texts

Campaign Forge can hand a text that you approved to another program: your CMS, an automation in n8n, or a script of your own. It sends the text as a signed HTTPS request. It publishes nothing itself. Single posts and emails can also go to [Buffer and Brevo](CONNECTORS.md) without a receiver of your own.

The webhook is off until you set it up. Then you send each text from its page, once it is approved.

## Set it up

1. Make a secret. The receiver needs the same one:

   ```bash
   python -c "import base64, secrets; print('whsec_' + base64.b64encode(secrets.token_bytes(32)).decode())"
   ```

2. Put both values into the environment of the server, or into `.env`, and start it again:

   ```bash
   CF_WEBHOOK_URL=https://hooks.example.com/campaign-forge
   CF_WEBHOOK_SECRET=whsec_...
   ```

3. Approve a text and choose **Send version N**. The page **Deliveries** shows what became of it; **Settings** has the link. The history of the campaign says when a text was delivered or given up.

| Setting | Default | Meaning |
| --- | --- | --- |
| `CF_WEBHOOK_URL` | (unset: off) | Where approved texts go. It must start with `https://`. |
| `CF_WEBHOOK_SECRET` | (unset) | Signs every message: `whsec_` and 24 to 64 random bytes in base64 |
| `CF_WEBHOOK_PRIVATE_HOSTS` | (empty) | Comma-separated hosts that may be on this computer or in a private network, and may use another port than 80 and 443 |
| `CF_WEBHOOK_ON_APPROVAL` | `false` | Send every text in the moment it is approved |

- **One webhook per server.** Everyone with an API key of this server sends to the same address.
- **A receiver in your own network** has to be named in `CF_WEBHOOK_PRIVATE_HOSTS`, for example `n8n.lan`. It still needs HTTPS. Only a receiver on the same computer may use `http://localhost`, and `localhost` has to be named there too.
- The server connects directly, not through a proxy.
- With `CF_WEBHOOK_ON_APPROVAL=true` an approval is also the order to send. Leave it off if somebody still looks at the whole campaign after its texts are approved.

## What is sent

```http
POST /campaign-forge HTTP/1.1
Content-Type: application/json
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

- `content` has the fields of the text, as `data` in the [HTTP API](API.md). `markdown` is the same text for reading.
- `language` is the one that the brief asks for, such as `it` or `pt-BR`, and `null` if it names none.
- `timestamp` in the body is the time of the approval. The header has the time of the attempt.
- **`simulated: true`** means that the offline demo wrote the text. Never publish one.

## Check that a message is genuine

The messages follow the [Standard Webhooks](https://www.standardwebhooks.com/) specification, so its libraries can check them. By hand:

1. Take the body as it came, before anything parses it.
2. Refuse a `webhook-timestamp` that is more than five minutes away from your clock.
3. Decode the part of the secret after `whsec_` from base64. That is the key.
4. Compute HMAC-SHA256 over `<webhook-id>.<webhook-timestamp>.<body>`, encode it in base64, and compare it with the part of `webhook-signature` after `v1,`. Use a comparison that takes the same time for every input.
5. Keep the `webhook-id`. If it comes again, answer with success and do nothing: your first answer got lost.

[`examples/webhook_receiver.py`](../examples/webhook_receiver.py) does this with the standard library of Python only.

## n8n

[`examples/n8n_webhook.json`](../examples/n8n_webhook.json) is a workflow for import. It checks the message and passes on `data`.

1. Import the file, put your secret into the node **Check the signature**, and connect your own nodes after it.
2. If you run n8n yourself, allow the module that computes the signature: `NODE_FUNCTION_ALLOW_BUILTIN=crypto`. With [task runners](https://docs.n8n.io/hosting/configuration/configuration-examples/modules-in-code-node/), set it on the runners.
3. Publish the workflow, and use its **production** address as `CF_WEBHOOK_URL`. The test address works only while the editor waits for a message.

n8n answers before the check runs. "Delivered" therefore means that n8n has the message; whether the check accepted it is in the executions of n8n.

## When something fails

| What happens | What the server does |
| --- | --- |
| Success (2xx) | Done |
| No connection, no answer within 10 seconds, or HTTP 408, 425, 429 or 5xx | It tries again after 15 seconds, 2 minutes, 10 minutes, 1 hour and 5 hours. Then the delivery has failed. |
| Any other answer | The delivery has failed, because the same request would fail again |
| A redirect | It is not followed, and the delivery has failed |
| The host has a private address or another port than 80 and 443, and is not in `CF_WEBHOOK_PRIVATE_HOSTS` | Nothing is sent, and the delivery has failed |
| The approval was taken back, or the brief or the brand has changed since it was given | Nothing is sent, because the text can still have an old price. If it is right, choose **Approve version N** on its page: that approves it as it is, and it can be sent. |
| The server was stopped | It goes on after the next start. What waited for more than a day is not sent. |

- **Send again** on the page **Deliveries**, or `POST /api/v2/webhook/deliveries/{id}/repeat`, starts anew. A failed delivery keeps its `webhook-id`. One that was delivered gets a new one, so that the receiver does not take it for a repeat.
- After you [restore a backup](DEPLOYMENT.md#back-up-and-restore), the server sends what was waiting in it, with the same ids, if that is less than a day old. On a second computer, leave `CF_WEBHOOK_URL` unset if you do not want this.
- The archive only hides a campaign. Its approved texts can still be sent, and what waits is sent. Deleting a campaign deletes what waits too.
- Every version is sent as it was approved. A newer version has to be approved and sent on its own.
- The page **Deliveries** has the last 1,000 deliveries to the webhook of each API key. It shows the host of the address only, because the path often holds a token, and never the secret.
