"""Receives approved texts from Campaign Forge and checks that they are genuine.

    export CF_WEBHOOK_SECRET=whsec_...          # the same value as on the server
    python examples/webhook_receiver.py 9000

On the server, for a receiver on the same computer:

    CF_WEBHOOK_URL=http://localhost:9000
    CF_WEBHOOK_PRIVATE_HOSTS=localhost

It needs only the standard library. docs/WEBHOOK.md describes the messages.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, HTTPServer

#: An older message may be a copy that somebody sends again.
MAX_AGE_S = 300
MAX_BYTES = 5_000_000


def is_genuine(secret: str, headers: Mapping[str, str], body: bytes) -> bool:
    """Whether the owner of ``secret`` sent exactly this body, within the last minutes."""
    moment = headers.get("webhook-timestamp", "")
    if not moment.isdecimal() or abs(time.time() - int(moment)) > MAX_AGE_S:
        return False
    key = base64.b64decode(secret.removeprefix("whsec_"))
    content = f"{headers.get('webhook-id', '')}.{moment}.".encode() + body
    expected = base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()
    # There can be several signatures, with a space between them.
    given = headers.get("webhook-signature", "").split(" ")
    return any(hmac.compare_digest(f"v1,{expected}".encode(), one.encode()) for one in given)


class Receiver(BaseHTTPRequestHandler):
    secret = ""
    #: What was taken already. A real receiver keeps the ids in its database.
    seen: set[str] = set()

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > MAX_BYTES:
            return self._answer(413)
        body = self.rfile.read(int(length))  # as it came: parsing it would change the bytes
        if not is_genuine(self.secret, self.headers, body):
            return self._answer(401)
        message_id = self.headers["webhook-id"]
        if message_id not in self.seen:  # the same one comes again if an answer got lost
            text = json.loads(body)["data"]
            print(f"{text['campaign_name']}: {text['title']}, version {text['version']}")
            print(text["markdown"])
            self.seen.add(message_id)
        self._answer(204)

    def _answer(self, status: int) -> None:
        self.send_response(status)
        self.end_headers()


if __name__ == "__main__":
    Receiver.secret = os.environ["CF_WEBHOOK_SECRET"]
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print(f"Waiting for texts on http://localhost:{port}")
    HTTPServer(("127.0.0.1", port), Receiver).serve_forever()
