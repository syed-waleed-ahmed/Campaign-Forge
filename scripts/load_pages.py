"""How long each page takes for a very large campaign. Not a part of CI.

    python scripts/load_pages.py [--campaigns 300] [--versions 500] [--imports 5] [--seconds 20]

It fills an account as ``load_test.py`` does. The first campaign then gets a text with many
versions and imports of nearly 20,000 rows each, which is the limit of one import. These phases
follow:

1. **Pages:** one reader opens every page, one after the other.
2. **A file of results** is checked, saved and deleted again.
3. **A conversation:** one question after the other to the assistant.
4. **Following:** eight pages follow runs, each asks every 2 seconds as the app does, while two
   people generate and save, and one reads.
5. **Two servers** on one database file, each with readers and one person who generates.

It fails if a request was answered with an error. Results depend on the machine, so compare
only runs on the same one.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

from load_test import KEY, Measured, fill, phase, read, served, write

from campaign_forge.api.gate import scope_for
from campaign_forge.config import isolated_settings
from campaign_forge.domain.campaign import CampaignDates
from campaign_forge.services import Platform

CHANNELS = ("Facebook", "Instagram", "LinkedIn", "Google Ads", "Email")
TAGS = 10
DAYS = 365
HEADER = "date,channel,utm_content,impressions,clicks,conversions,spend,revenue\n"


def report_of(year: int) -> bytes:
    """A year of numbers for each channel and text: 18,250 rows."""
    lines = [HEADER]
    for day in range(DAYS):
        on = date(year, 1, 1) + timedelta(days=day)
        for number, channel in enumerate(CHANNELS):
            for tag in range(1, TAGS + 1):
                clicks = (day * 7 + number * 3 + tag) % 90
                lines.append(
                    f"{on},{channel},ads-{tag}-v1,{clicks * 40 + 100},{clicks},{clicks // 9},"
                    f"{clicks * 0.41:.2f},{clicks * 1.3:.2f}\n"
                )
    return "".join(lines).encode()


def enlarge(folder: Path, versions: int, imports: int) -> tuple[str, str]:
    """The campaign that was changed last gets ``versions`` of its copy, and ``imports``."""
    platform = Platform(
        isolated_settings(provider="fake", memory_db=folder / "load.db", runs_dir=folder / "runs")
    )
    scope = scope_for(KEY)
    campaign = platform.campaigns.page(scope, limit=1)[0][0].campaign
    view = platform.campaigns.view(scope, campaign.id)
    text = next(content for content in view.content if content.item.name == "copy")
    base = text.version.number
    while base < versions:
        data = {**text.version.artifact.data, "tagline": f"Edited {base}"}
        base = platform.campaigns.edit(
            scope, campaign.id, text.item.id, base=base, data=data
        ).version.number
    for year in range(imports):
        platform.results.add(scope, campaign.id, report_of(2021 + year), name=f"{year}.csv")
    revision = platform.campaigns.view(scope, campaign.id).campaign.revision
    dates = CampaignDates(start=date(2026, 1, 1))
    platform.campaigns.update(scope, campaign.id, revision=revision, dates=dates)
    platform.close()
    return campaign.id, text.item.id


def look(client: Measured, campaign: str, item: str) -> None:
    """Every page of the app that grows with the data."""
    path = f"/campaigns/{campaign}"
    client.ask("list, first 50", "GET", "/campaigns?limit=50")
    cursor, asked = "", 0
    while page := client.ask("list, 100", "GET", f"/campaigns?limit=100{cursor}"):
        asked += 1
        if not page["next"]:
            client.times["list, all pages"].append(sum(client.times["list, 100"][-asked:]))
            break
        cursor = f"&cursor={page['next']}"
    client.ask("campaign", "GET", path)
    client.ask("launch check", "GET", f"{path}/launch")
    client.ask("text", "GET", f"{path}/content/{item}")
    client.ask("its versions", "GET", f"{path}/content/{item}/versions")
    client.ask("history, first page", "GET", f"{path}/activity")
    client.ask("calendar", "GET", f"{path}/calendar")
    client.ask("results", "GET", f"{path}/results")
    client.ask(
        "two texts compared", "GET", f"{path}/results/compare?first=ads-1-v1&second=ads-2-v1"
    )
    client.ask("export, ads.csv", "GET", f"{path}/exports/ads.csv")
    client.ask("export, all as JSON", "GET", f"{path}/export?format=json")


def bring_in(client: Measured, campaign: str) -> None:
    """A file at the limit is checked, saved and taken out again."""
    path = f"/campaigns/{campaign}/results"
    file = report_of(2030)
    client.ask("import: check", "POST", f"{path}/preview", content=file)
    saved = client.ask("import: save", "POST", f"{path}/imports?name=x.csv", content=file)
    if saved:
        client.ask("import: delete", "DELETE", f"{path}/imports/{saved['imports'][0]['id']}")


def talk(client: Measured, campaign: str) -> None:
    """A question about the campaign, until its answer is there. The demo answers at once."""
    path = f"/campaigns/{campaign}/assistant"
    start = time.perf_counter()
    question = {"question": "Which channel did best, and write the email again?"}
    said = client.ask("assistant: ask", "POST", f"{path}/messages", json=question)
    while said and said["turns"][-1]["state"] == "working":
        time.sleep(0.05)
        said = client.ask("assistant: read", "GET", path)
    client.times["assistant: until answered"].append(time.perf_counter() - start)


def follow(client: Measured, campaign: str) -> None:
    client.ask("follow a run", "GET", f"/campaigns/{campaign}/run")
    time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--campaigns", type=int, default=300)
    parser.add_argument("--versions", type=int, default=500)
    parser.add_argument("--imports", type=int, default=5)
    parser.add_argument("--seconds", type=float, default=20, help="Of each phase")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        fill(folder, args.campaigns)
        campaign, item = enlarge(folder, args.versions, args.imports)
        size = (folder / "load.db").stat().st_size / 1e6
        print(
            f"{args.campaigns} campaigns, one with a text in {args.versions} versions and "
            f"{args.imports} imports of {DAYS * len(CHANNELS) * TAGS:,} rows: {size:.0f} MB",
            flush=True,
        )
        with served(folder) as one, served(folder) as two:
            client = Measured(one)
            listed = client.ask("list", "GET", "/campaigns?limit=5")["campaigns"]
            used = [found["id"] for found in listed if found["id"] != campaign]
            errors = phase(
                "Pages, one reader", [one], args.seconds, [lambda c: look(c, campaign, item)]
            )
            errors += phase(
                "A file of results", [one], args.seconds, [lambda c: bring_in(c, campaign)]
            )
            errors += phase("A conversation", [one], args.seconds, [lambda c: talk(c, campaign)])
            writers = [lambda c, own=own: write(c, own) for own in used[:2]]
            followers = [lambda c, own=used[n % 2]: follow(c, own) for n in range(8)]
            readers = [lambda c: read(c, 5)]
            errors += phase("Following runs", [one], args.seconds, [*followers, *writers, *readers])
            both = [*readers * 6, *writers]
            errors += phase("Two servers on one file", [one, two], args.seconds, both)
        log = (folder / "server.log").read_text(encoding="utf-8", errors="replace").splitlines()
        for line in [line for line in log if "WARNING" in line or "ERROR" in line][:20]:
            print(f"  server: {line}")
    print("\nFAILED" if errors else "\nNo request failed.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
