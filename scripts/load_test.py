"""A load test of one server with much data, for about a minute. Not a part of CI.

``load_pages.py`` measures each page of a very large campaign, and two servers on one file.

    python scripts/load_test.py [--seconds 40] [--campaigns 1000] [--readers 8]

It makes a temporary folder with a full account (1,000 campaigns is the limit), starts the
real server on it with simulated answers, and measures three phases:

1. **Quiet:** one reader.
2. **Load:** many readers, while runs write their checkpoints and texts, people save, and a
   second process writes into the same database, as the command line does.
3. **Long write:** one reader and one person who saves, while the second process holds the
   write lock for a second at a time. Saving has to wait for it, reading has not.

It prints how long each kind of request took, and fails if one was answered with an error.
Results depend on the machine, so compare only runs on the same one.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

from campaign_forge.api.gate import scope_for
from campaign_forge.config import isolated_settings
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.services import Platform

KEY = "load-test-key-0123456789"
BRIEF = {
    "product_name": "EcoSip Reusable Bottle",
    "product_description": "An insulated bottle that keeps drinks cold for 24 hours.",
    "target_audience": "Commuters who carry their own water",
    "goal": "Orders in the first month",
    "tone": "Plain and friendly",
    "channels": ["instagram", "email"],
}
VERSIONS = 3
IDS = ("id", "campaign_id", "item_id", "run_id", "output_id")
TABLES = ("campaigns", "campaign_runs", "content_items", "content_versions")


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def fill(folder: Path, campaigns: int) -> None:
    """One campaign from a real (simulated) run, and copies of it."""
    settings = isolated_settings(
        provider="fake", memory_db=folder / "load.db", runs_dir=folder / "runs"
    )
    platform = Platform(settings)
    scope = scope_for(KEY)
    first = platform.campaigns.create(
        scope, name="Campaign", workflow="full-campaign", brief=BriefDraft.model_validate(BRIEF)
    )
    platform.campaigns.generate(scope, first.id, revision=1)
    platform.runs.wait(60)
    platform.campaigns.view(scope, first.id)
    platform.close()
    connection = sqlite3.connect(folder / "load.db")
    connection.row_factory = sqlite3.Row
    with connection:
        for table in TABLES:
            rows = [dict(row) for row in connection.execute(f"SELECT * FROM {table}")]
            if table == "content_versions":
                rows += [
                    {**row, "number": number, "output_id": f"{row['output_id']}-v{number}"}
                    for row in rows
                    for number in range(2, VERSIONS + 1)
                ]
                connection.execute("DELETE FROM content_versions")
            else:
                connection.execute(f"DELETE FROM {table}")
            marks = ", ".join(f":{column}" for column in rows[0])
            connection.executemany(
                f"INSERT INTO {table} ({', '.join(rows[0])}) VALUES ({marks})",
                ({**row, **_copied(row, n)} for n in range(campaigns) for row in rows),
            )
    connection.close()


def _copied(row: dict[str, Any], n: int) -> dict[str, Any]:
    return {column: f"{row[column]}-{n}" for column in IDS if row.get(column)}


# --------------------------------------------------------------------------- #
# The server and the second process
# --------------------------------------------------------------------------- #
@contextmanager
def served(folder: Path) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    environment = {
        **os.environ,
        "CF_PROVIDER": "fake",
        "CF_API_KEYS": KEY,
        "CF_MEMORY_DB": str(folder / "load.db"),
        "CF_RUNS_DIR": str(folder / "runs"),
        "CF_API_RATE_LIMIT": "10000",
        "CF_API_RUN_LIMIT": "1000",
    }
    log = (folder / "server.log").open("a", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "campaign_forge.api", "--port", str(port)],
        cwd=folder,  # so that no .env file is read
        env=environment,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(200):
            try:
                if httpx.get(f"{base}/health").status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            raise SystemExit(f"The server did not start:\n{(folder / 'server.log').read_text()}")
        yield base
    finally:
        server.terminate()
        server.wait(30)
        log.close()


def other_process(
    path: str, hold_s: float, stop: Any, times: Any
) -> None:  # pragma: no cover - runs in a process of its own
    """Writes like the command line, or holds the write lock for ``hold_s`` each time."""
    store = SqliteMemoryStore(path)
    holder = sqlite3.connect(path, timeout=30, isolation_level=None)
    scope = scope_for(KEY)
    while not stop.is_set():
        start = time.perf_counter()
        if hold_s:
            holder.execute("BEGIN IMMEDIATE")
            time.sleep(hold_s)
            holder.execute("ROLLBACK")
        else:
            store.add_document(scope, kind="note", title="Load", text="A note. " * 20, ref="load")
            times.append(time.perf_counter() - start)
        time.sleep(0.02)
    holder.close()
    store.close()


@contextmanager
def second_process(folder: Path, hold_s: float) -> Iterator[Any]:
    context = multiprocessing.get_context("spawn")
    with context.Manager() as manager:
        stop, times = manager.Event(), manager.list()
        process = context.Process(
            target=other_process, args=(str(folder / "load.db"), hold_s, stop, times)
        )
        process.start()
        try:
            yield times
        finally:
            stop.set()
            process.join(60)


# --------------------------------------------------------------------------- #
# Clients
# --------------------------------------------------------------------------- #
class Measured:
    """An HTTP client that notes how long every kind of request took."""

    def __init__(self, base: str) -> None:
        self._client = httpx.Client(base_url=base, headers={"X-API-Key": KEY}, timeout=60)
        self.pause = 0.0
        self.times: dict[str, list[float]] = defaultdict(list)
        self.errors: list[str] = []

    def ask(self, what: str, method: str, path: str, **options: Any) -> Any:
        start = time.perf_counter()
        try:
            answer = self._client.request(method, f"/api/v2{path}", **options)
        except httpx.HTTPError as exc:
            self.errors.append(f"{what}: {type(exc).__name__}")
            return None
        self.times[what].append(time.perf_counter() - start)
        time.sleep(self.pause)
        if answer.status_code >= 400:
            self.errors.append(f"{what}: {answer.status_code} {answer.text[:200]}")
            return None
        return answer.json() if "json" in answer.headers["content-type"] else answer.content


def read(client: Measured, rounds: int) -> None:
    """What the app asks for when someone looks around."""
    cursor = ""
    for page in range(rounds):
        found = client.ask("list (50 of all)", "GET", f"/campaigns?limit=50{cursor}")
        if not found:
            return
        cursor = f"&cursor={found['next']}" if found["next"] else ""
        campaign = found["campaigns"][page % len(found["campaigns"])]["id"]
        detail = client.ask("one campaign", "GET", f"/campaigns/{campaign}")
        if detail and detail["content"]:
            item = detail["content"][0]["id"]
            client.ask("one text", "GET", f"/campaigns/{campaign}/content/{item}")
            client.ask("its versions", "GET", f"/campaigns/{campaign}/content/{item}/versions")


def save(client: Measured, campaign: str) -> None:
    """A person who writes a brief: it is saved again and again."""
    path = f"/campaigns/{campaign}"
    detail = client.ask("one campaign", "GET", path)
    if detail:
        brief = {**BRIEF, "goal": f"Orders, attempt {time.monotonic_ns()}"}
        body = {"revision": detail["revision"], "brief": brief}
        client.ask("save a brief", "PATCH", path, json=body)
        time.sleep(0.2)


def write(client: Measured, campaign: str) -> None:
    """A person who changes a brief, generates, waits, and edits a text."""
    path = f"/campaigns/{campaign}"
    detail = client.ask("one campaign", "GET", path)
    if not detail:
        return
    brief = {**BRIEF, "goal": f"Orders, attempt {time.monotonic_ns()}"}
    body = {"revision": detail["revision"], "brief": brief}
    saved = client.ask("save a brief", "PATCH", path, json=body)
    if not saved:
        return
    client.ask("plan", "GET", f"{path}/plan")
    run = client.ask("generate", "POST", f"{path}/generate", json={"revision": saved["revision"]})
    while run and run["run"] and run["run"]["running"]:
        time.sleep(0.1)
        run = client.ask("one campaign", "GET", path)
    if run:
        item = next(item for item in run["content"] if item["name"] == "copy")
        text = client.ask("one text", "GET", f"{path}/content/{item['id']}")
        data = {**text["data"], "tagline": f"Edited {time.monotonic_ns()}"}
        edit = {"base_version": text["newest_version"], "data": data}
        client.ask("save a text", "POST", f"{path}/content/{item['id']}/versions", json=edit)


def phase(
    name: str, bases: Sequence[str], seconds: float, workers: list[Callable[[Measured], None]]
) -> int:
    """Runs every worker again and again at the same time. Returns the number of errors.

    With two servers in ``bases``, the workers take turns: one asks the first, the next the
    second.
    """
    end = time.monotonic() + seconds
    clients = [Measured(bases[n % len(bases)]) for n in range(len(workers))]
    for client in clients:  # all of them together stay under the highest limit of a key
        client.pause = len(clients) / 150

    def repeat(work: Callable[[Measured], None], client: Measured) -> None:
        while time.monotonic() < end and not client.errors:
            work(client)

    threads = [
        threading.Thread(target=repeat, args=pair) for pair in zip(workers, clients, strict=True)
    ]
    start = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    took = time.monotonic() - start
    times: dict[str, list[float]] = defaultdict(list)
    for client in clients:
        for what, values in client.times.items():
            times[what] += values
    total = sum(map(len, times.values()))
    print(f"\n{name}: {total} requests in {took:.0f} s ({total / took:.0f} per second)")
    report(times)
    errors = [error for client in clients for error in client.errors]
    for error in errors:
        print(f"  FAILED {error}")
    return len(errors)


def report(times: dict[str, list[float]]) -> None:
    print(f"  {'':22}{'count':>7}{'median':>10}{'95%':>10}{'slowest':>10}")
    for what, values in sorted(times.items()):
        ordered = sorted(values)
        marks = (len(ordered) // 2, int(len(ordered) * 0.95), len(ordered) - 1)
        cells = "".join(f"{ordered[mark] * 1000:>7.0f} ms" for mark in marks)
        print(f"  {what:22}{len(ordered):>7}{cells}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=40, help="Of the load phase")
    parser.add_argument("--campaigns", type=int, default=1000)
    parser.add_argument("--readers", type=int, default=8)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        start = time.monotonic()
        fill(folder, args.campaigns)
        size = (folder / "load.db").stat().st_size / 1e6
        took = time.monotonic() - start
        print(f"{args.campaigns} campaigns, {size:.0f} MB, made in {took:.0f} s", flush=True)
        with served(folder) as base:
            listed = httpx.get(
                f"{base}/api/v2/campaigns?limit=2", headers={"X-API-Key": KEY}, timeout=60
            )
            used = [campaign["id"] for campaign in json.loads(listed.text)["campaigns"]]
            readers = [lambda client: read(client, 20)] * args.readers
            writers = [lambda client, own=own: write(client, own) for own in used]
            errors = phase("Quiet", [base], 5, readers[:1])
            with second_process(folder, 0) as times:
                errors += phase("Load", [base], args.seconds, [*readers, *writers])
                report({"other process: note": list(times)})
            with second_process(folder, 1.0):
                workers = [readers[0], lambda client: save(client, used[0])]
                errors += phase("Long write elsewhere", [base], 10, workers)
        log = (folder / "server.log").read_text(encoding="utf-8", errors="replace").splitlines()
        for line in [line for line in log if "WARNING" in line or "ERROR" in line][:20]:
            print(f"  server: {line}")
    print("\nFAILED" if errors else "\nNo request failed.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
