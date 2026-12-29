"""``campaign-forge backup`` and ``campaign-forge restore``: everything in one file.

A backup can be made while the server runs. To restore one, stop the server first.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markup import escape

from . import __version__
from .config import Settings
from .services.backup import (
    Manifest,
    Restored,
    check_backup,
    create_backup,
    default_name,
    restore_backup,
)


def add_backup_commands(subparsers: Any) -> None:
    backup = subparsers.add_parser(
        "backup", help="Save campaigns, brands, notes, history, runs and saved briefs in one file"
    )
    backup.add_argument(
        "file", nargs="?", type=Path, help="Default: campaign-forge-<time>.zip in this folder"
    )
    backup.set_defaults(func=cmd_backup)

    restore = subparsers.add_parser("restore", help="Put the data of a backup in its place")
    restore.add_argument("file", type=Path)
    restore.add_argument(
        "--check", action="store_true", help="Only read the file and say if it is good"
    )
    restore.add_argument(
        "--replace",
        action="store_true",
        help="Use the backup although there is data; that data is renamed and kept",
    )
    restore.set_defaults(func=cmd_restore)
    for parser in (backup, restore):
        parser.add_argument("--json", action="store_true", help="Emit JSON to stdout")
        parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
        parser.set_defaults(needs_settings=True)


def cmd_backup(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    target = args.file or Path(default_name())
    manifest = create_backup(settings, target, version=__version__)
    if args.json:
        print(json.dumps({"file": str(target), **_numbers(manifest)}))
        return 0
    size = f"{target.stat().st_size / 1e6:.2f} MB"
    console.print(f"[green]Saved[/green] {escape(str(target))} ({size}): {_text(manifest)}.")
    console.print(
        "It has no keys and no settings: keep those apart. Campaigns that belong to an API key "
        "can be opened only with the same key."
    )
    return 0


def cmd_restore(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    if args.check:
        restored = Restored(check_backup(args.file), kept=())
    else:
        restored = restore_backup(settings, args.file, replace=args.replace)
    manifest, kept = restored.manifest, restored.kept
    if args.json:
        print(json.dumps({**_numbers(manifest), "kept": [str(path) for path in kept]}))
        return 0
    made = f"{manifest.created_at:%Y-%m-%d %H:%M} UTC with version {manifest.version}"
    done = "Good" if args.check else "Restored"
    console.print(f"[green]{done}:[/green] a backup made on {made}. It has {_text(manifest)}.")
    if kept:
        console.print("What was there before is kept. Delete it when you no longer need it:")
        for path in kept:
            console.print(f"  {path}", markup=False, highlight=False, soft_wrap=True)
    return 0


def _numbers(manifest: Manifest) -> dict[str, Any]:
    return {
        "created_at": manifest.created_at.isoformat(),
        "version": manifest.version,
        "database": manifest.has_database,
        "run_files": manifest.runs,
        "saved_briefs": manifest.briefs,
    }


def _text(manifest: Manifest) -> str:
    parts = ["the database"] if manifest.has_database else []
    for number, name in ((manifest.runs, "run"), (manifest.briefs, "saved brief")):
        if number:
            parts.append(f"{number} {name}{'s' if number > 1 else ''}")
    return ", ".join(parts)
