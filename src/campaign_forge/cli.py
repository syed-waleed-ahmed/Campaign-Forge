"""Command-line interface for Campaign Forge.

* ``run`` and ``batch``: the four-agent pipeline of version 1, for one brief or for
  a JSON file of briefs.
* ``plan``, ``execute``, ``runs``, ``workflows``, ``agents``: any workflow, with
  checkpoints (:mod:`campaign_forge.cli_runs`).
* ``memory``: brand profiles, notes and history (:mod:`campaign_forge.cli_memory`).
* ``bench``: a workflow over a dataset (:mod:`campaign_forge.cli_bench`).
* ``serve``: the web app on this computer (:mod:`campaign_forge.cli_serve`).
* ``backup`` and ``restore``: everything in one file (:mod:`campaign_forge.cli_backup`).

Without a subcommand, ``run`` is assumed, so ``python main.py`` starts the
interactive prompts.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .cli_backup import add_backup_commands
from .cli_bench import add_bench_command
from .cli_claims import add_claims_command
from .cli_members import add_members_commands
from .cli_memory import add_memory_commands
from .cli_runs import add_engine_commands
from .cli_serve import add_serve_command
from .config import MAX_WORKERS, Settings, apply_overrides, get_settings
from .exceptions import CampaignForgeError, ConfigurationError
from .loaders import load_briefs
from .logging_config import configure_logging
from .models import CampaignBrief, CampaignResult
from .workflow import BatchItemResult, CampaignWorkflow

_BRIEF_FIELDS: list[tuple[str, str, str]] = [
    ("product_name", "--product-name", "Product name"),
    ("description", "--description", "Product description"),
    ("audience", "--audience", "Target audience"),
    ("goal", "--goal", "Campaign goal"),
    ("tone", "--tone", "Desired tone (e.g. friendly, premium)"),
]
_KNOWN_COMMANDS = {
    "run",
    "batch",
    "agents",
    "workflows",
    "plan",
    "execute",
    "runs",
    "memory",
    "members",
    "bench",
    "claims",
    "serve",
    "backup",
    "restore",
}


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def _add_brief_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--product-name", dest="product_name", help="Name of the product")
    parser.add_argument("--description", dest="description", help="Short product description")
    parser.add_argument("--audience", dest="audience", help="Target audience")
    parser.add_argument("--goal", dest="goal", help="Campaign goal (e.g. signups, sales)")
    parser.add_argument("--tone", dest="tone", help="Tone of voice (e.g. fun, professional)")
    parser.add_argument(
        "--channels",
        dest="channels",
        help="Comma-separated channels (e.g. instagram, tiktok, email)",
    )


def _worker_count(value: str) -> int:
    """argparse type for ``--workers``: an integer within the Settings bounds."""
    try:
        count = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}") from None
    if not 1 <= count <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_WORKERS}, got {count}")
    return count


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output-dir", dest="output_dir", type=Path, help="Directory for output")
    parser.add_argument("--no-save", action="store_true", help="Do not write result files")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="campaign-forge",
        description="Multi-agent marketing campaign generator.",
    )
    parser.add_argument("--version", action="version", version=f"campaign-forge {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Generate a single campaign")
    _add_brief_arguments(run_parser)
    _add_common_arguments(run_parser)
    run_parser.set_defaults(func=cmd_run)

    batch_parser = subparsers.add_parser("batch", help="Generate campaigns from a JSON file")
    batch_parser.add_argument("input", type=Path, help="Path to a JSON file of briefs")
    batch_parser.add_argument(
        "--workers", type=_worker_count, help=f"Max concurrent campaigns (1-{MAX_WORKERS})"
    )
    _add_common_arguments(batch_parser)
    batch_parser.set_defaults(func=cmd_batch)

    add_engine_commands(subparsers, _add_common_arguments)
    add_memory_commands(subparsers, _add_common_arguments)
    add_bench_command(subparsers, _add_common_arguments)
    add_claims_command(subparsers, _add_common_arguments)
    add_serve_command(subparsers)
    add_members_commands(subparsers)
    add_backup_commands(subparsers)
    return parser


# --------------------------------------------------------------------------- #
# Settings / brief construction
# --------------------------------------------------------------------------- #
def _resolve_settings(args: argparse.Namespace) -> Settings:
    overrides: dict[str, Any] = {}
    if getattr(args, "output_dir", None) is not None:
        overrides["output_dir"] = args.output_dir
    if getattr(args, "workers", None):
        overrides["max_workers"] = args.workers
    if getattr(args, "verbose", False):
        overrides["log_level"] = "DEBUG"
    # Not model_copy(update=...), which skips validation.
    return apply_overrides(get_settings(), overrides)


def _brief_from_args(args: argparse.Namespace, console: Console) -> CampaignBrief:
    """Build a validated brief from CLI flags, prompting for any missing fields."""
    interactive = sys.stdin.isatty()
    values: dict[str, str] = {}
    missing: list[str] = []

    for dest, flag, label in _BRIEF_FIELDS:
        value = (getattr(args, dest, None) or "").strip()
        if not value and interactive:
            value = console.input(f"[bold]{label}[/bold]: ").strip()
        if not value:
            missing.append(flag)
        values[dest] = value

    channels = (getattr(args, "channels", None) or "").strip()
    if not channels and interactive:
        channels = console.input("[bold]Channels[/bold] (comma-separated): ").strip()
    if not channels:
        missing.append("--channels")

    if missing:
        raise ConfigurationError(
            "Missing required field(s): "
            + ", ".join(missing)
            + ". Provide the flag(s) or run in an interactive terminal."
        )

    try:
        return CampaignBrief(
            product_name=values["product_name"],
            product_description=values["description"],
            target_audience=values["audience"],
            goal=values["goal"],
            tone=values["tone"],
            channels=channels,
        )
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid campaign brief:\n{exc}") from exc


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def _render_result(console: Console, result: CampaignResult) -> None:
    console.print(
        Panel(
            Markdown(result.final_brief),
            title=f"Campaign Brief - {result.brief.product_name}",
            border_style="cyan",
        )
    )
    if result.image_prompts:
        console.print("\n[bold]Image prompts[/bold]")
        for index, prompt in enumerate(result.image_prompts, start=1):
            console.print(f"  {index}. {prompt}")
    console.print(f"\n[dim]model={result.model} | {result.duration_seconds:.1f}s[/dim]")


def _render_batch_summary(console: Console, results: list[BatchItemResult]) -> None:
    table = Table(title="Batch summary", show_lines=False)
    table.add_column("#", justify="right", style="cyan", no_wrap=True)
    table.add_column("Product")
    table.add_column("Status", no_wrap=True)
    table.add_column("Detail", overflow="fold")

    for item in results:
        if item.ok:
            assert item.result is not None
            table.add_row(
                str(item.index + 1),
                item.brief.product_name,
                "[green]ok[/green]",
                f"{item.result.duration_seconds:.1f}s",
            )
        else:
            table.add_row(
                str(item.index + 1),
                item.brief.product_name,
                "[red]failed[/red]",
                escape(item.error or "unknown error"),
            )
    console.print(table)


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_run(args: argparse.Namespace, console: Console) -> int:
    settings = _resolve_settings(args)
    configure_logging(
        settings.log_level,
        secrets=settings.secret_values(),
        log_format=settings.log_format,
    )
    brief = _brief_from_args(args, console)

    workflow = CampaignWorkflow(settings)
    result = workflow.run(brief)

    saved_path: Path | None = None
    if not args.no_save:
        saved_path = result.save(settings.output_dir)

    if args.json:
        payload = result.to_dict()
        payload["saved_path"] = str(saved_path) if saved_path else None
        print(json.dumps(payload, indent=2))
    else:
        _render_result(console, result)
        if saved_path is not None:
            console.print(f"[green]Saved[/green] {saved_path}")
    return 0


def cmd_batch(args: argparse.Namespace, console: Console) -> int:
    settings = _resolve_settings(args)
    configure_logging(
        settings.log_level,
        secrets=settings.secret_values(),
        log_format=settings.log_format,
    )
    briefs = load_briefs(args.input)

    lock = threading.Lock()
    completed = 0
    total = len(briefs)
    saved: dict[int, Path] = {}
    save_errors: dict[int, str] = {}

    def on_result(item: BatchItemResult) -> None:
        # Save each campaign as soon as it finishes: an interrupted or crashed
        # batch keeps every result that was already complete.
        nonlocal completed
        with lock:
            completed += 1
            if item.ok and item.result is not None and not args.no_save:
                try:
                    saved[item.index] = item.result.save(settings.output_dir)
                except OSError as exc:
                    save_errors[item.index] = f"could not save: {exc}"
            status = "[green]ok[/green]" if item.ok else "[red]failed[/red]"
            if item.index in save_errors:
                status = "[red]not saved[/red]"
            if not args.json:
                console.print(
                    f"[dim]({completed}/{total})[/dim] {item.brief.product_name}: {status}"
                )

    workflow = CampaignWorkflow(settings)
    results = workflow.run_batch(briefs, max_workers=args.workers, on_result=on_result)

    if args.json:
        payload = [
            {
                "index": item.index,
                "product_name": item.brief.product_name,
                "ok": item.ok,
                "error": item.error or save_errors.get(item.index),
                "saved_path": str(saved[item.index]) if item.index in saved else None,
                "result": item.result.to_dict() if item.result is not None else None,
            }
            for item in results
        ]
        print(json.dumps(payload, indent=2))
    else:
        _render_batch_summary(console, results)
        if saved:
            console.print(f"[green]Saved {len(saved)} brief(s) to[/green] {settings.output_dir}")
        for index, message in sorted(save_errors.items()):
            console.print(f"[red]Brief {index + 1}:[/red] {escape(message)}")

    return 0 if all(item.ok for item in results) and not save_errors else 1


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def _tolerant_streams() -> None:
    """Replace characters the console cannot encode instead of crashing.

    On Windows a redirected stdout uses the ANSI code page (cp1252), which cannot
    encode characters models often write (a non-breaking hyphen, emoji). Printing
    the final brief would then raise ``UnicodeEncodeError`` after the run completed.
    Only the terminal copy is affected: run records and exports keep the exact text.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure) and getattr(stream, "errors", None) == "strict":
            reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _tolerant_streams()
    raw_args = list(sys.argv[1:] if argv is None else argv)
    # Default to the `run` subcommand unless an explicit command or a top-level
    # help/version flag is given (preserves the interactive `python main.py` UX).
    top_level_flags = {"-h", "--help", "--version"}
    if not raw_args:
        raw_args = ["run"]
    elif raw_args[0] not in _KNOWN_COMMANDS and raw_args[0] not in top_level_flags:
        raw_args = ["run", *raw_args]

    parser = build_parser()
    args = parser.parse_args(raw_args)
    console = Console()

    try:
        if getattr(args, "needs_settings", False):
            settings = _resolve_settings(args)
            configure_logging(
                settings.log_level,
                secrets=settings.secret_values(),
                log_format=settings.log_format,
            )
            exit_code: int = args.func(args, console, settings)
        else:
            exit_code = args.func(args, console)
    except ConfigurationError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {escape(str(exc))}")
        return 2
    except CampaignForgeError as exc:
        console.print(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        return 1
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        return 130
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
