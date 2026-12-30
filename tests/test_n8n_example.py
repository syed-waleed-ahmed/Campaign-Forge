"""The n8n workflow in examples/: it can be imported, has no secret, and checks what we sign."""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.tools.webhook import sign

WORKFLOW = Path(__file__).parents[1] / "examples" / "n8n_webhook.json"
PLACEHOLDER = "whsec_PUT_YOUR_SECRET_HERE"
KEY = b"a key of thirty-two bytes, not less"
SECRET = "whsec_" + base64.b64encode(KEY).decode()
BODY = json.dumps(
    {
        "type": "text.approved",
        "data": {"title": "Gr\xfc\xdfe aus K\xf6ln, perch\xe9 no? \u65e5\u672c\u8a9e \U0001f6b2"},
    },
    ensure_ascii=False,
).encode()

#: Runs the code of a Code node as n8n does it: with few globals, and without any module.
RUNNER = r"""
const { readFileSync } = require('node:fs');
const vm = require('node:vm');
const { code, messages } = JSON.parse(readFileSync(0, 'utf8'));
const run = async ({ headers, body }) => {
  const context = vm.createContext({
    Buffer,
    require: (name) => { throw new Error(`Module '${name}' is disallowed`); },
    $input: { first: () => ({ json: { headers } }) },
    helpers: { getBinaryDataBuffer: async () => Buffer.from(body, 'base64') },
  });
  try {
    return { items: await vm.runInContext(`(async function () {${code}\n})()`, context) };
  } catch (error) {
    return { error: error.message };
  }
};
Promise.all(messages.map(run)).then((all) => console.log(JSON.stringify(all)));
"""


def _nodes() -> dict[str, Any]:
    workflow = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    return {node["name"]: node for node in workflow["nodes"]}


def test_the_workflow_has_no_secret_and_needs_none_of_n8ns_credentials() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.findall(r"whsec_[\w+/=]+", text) == [PLACEHOLDER]
    assert not any("credentials" in node for node in _nodes().values())
    assert "pinData" not in json.loads(text)  # n8n exports the messages of a test with it


def test_the_workflow_answers_after_the_check() -> None:
    nodes = _nodes()
    connections = json.loads(WORKFLOW.read_text(encoding="utf-8"))["connections"]
    after = {
        name: [[to["node"] for to in branch] for branch in outputs["main"]]
        for name, outputs in connections.items()
    }
    assert after == {
        "Webhook": [["Check the signature"]],
        "Check the signature": [["Accept"], ["Refuse"]],
        "Accept": [["Leave out repeats"]],
    }
    webhook = nodes["Webhook"]["parameters"]
    assert webhook["responseMode"] == "responseNode"
    assert webhook["options"]["rawBody"] is True
    # The second output of the check exists only with this setting.
    assert nodes["Check the signature"]["onError"] == "continueErrorOutput"
    codes = {name: nodes[name]["parameters"]["options"] for name in ("Accept", "Refuse")}
    # An answer such as 401 is not asked for again, one of 5xx is.
    assert codes == {"Accept": {"responseCode": 204}, "Refuse": {"responseCode": 401}}


def _run(messages: list[tuple[dict[str, str], bytes]], secret: str = SECRET) -> list[Any]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("this computer has no Node.js")
    code = _nodes()["Check the signature"]["parameters"]["jsCode"]
    asked = {
        "code": code.replace(PLACEHOLDER, secret),
        "messages": [
            {"headers": headers, "body": base64.b64encode(body).decode()}
            for headers, body in messages
        ],
    }
    done = subprocess.run(
        [node, "-e", RUNNER],
        input=json.dumps(asked).encode(),
        capture_output=True,
        timeout=60,
        check=True,
    )
    answers: list[Any] = json.loads(done.stdout)
    return answers


def _headers(body: bytes = BODY, age: int = 0, key: bytes = KEY, **changed: str) -> dict[str, str]:
    moment = int(time.time()) - age
    signature = sign(key, "msg_1", moment, body)
    values = {"id": "msg_1", "timestamp": str(moment), "signature": signature, **changed}
    return {f"webhook-{name}": value for name, value in values.items()}


def test_the_check_takes_what_the_server_signs() -> None:
    # Around 55 and 64 bytes SHA-256 needs another block.
    bodies = [BODY, *(json.dumps({"data": {"t": "x" * n}}).encode() for n in (*range(64), 5000))]
    answers = _run([(_headers(body), body) for body in bodies])
    assert answers == [{"items": [{"json": json.loads(body)["data"]}]} for body in bodies]
    for key in (b"k" * 24, bytes(range(192, 256))):
        secret = "whsec_" + base64.b64encode(key).decode()
        assert "items" in _run([(_headers(key=key), BODY)], secret)[0]


def test_the_check_refuses_everything_else() -> None:
    other = BODY.replace("\xfc".encode(), b"u")
    answers = _run(
        [
            (_headers(), other),
            (_headers(key=b"another key of thirty-two bytes."), BODY),
            (_headers(id="msg_2"), BODY),
            (_headers(timestamp="now"), BODY),
            (_headers(signature="v1,"), BODY),
            (_headers(age=301), BODY),
            (_headers(age=-310), BODY),
            ({}, BODY),
        ]
    )
    assert {answer.get("error") for answer in answers} == {
        "This message is not from your Campaign Forge, or it is old."
    }


def test_the_check_takes_nothing_before_it_has_a_secret() -> None:
    """The placeholder is public, so a message that is signed with it proves nothing."""
    known = base64.urlsafe_b64decode(PLACEHOLDER.removeprefix("whsec_"))
    (answer,) = _run([(_headers(key=known), BODY)], PLACEHOLDER)
    assert answer == {"error": "Put the value of CF_WEBHOOK_SECRET into this node."}
