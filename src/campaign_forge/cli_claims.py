"""``campaign-forge claims``: how well the word rules for claims work on labelled sentences.

No model is called and no setting is needed. The rules of a language are measured whether or
not they are switched on.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .domain.language import language_name
from .evaluation.claims import SAME_AUTHOR, ClaimScore, load_claim_texts, measure_claims


def add_claims_command(subparsers: Any, common: Any) -> None:
    claims = subparsers.add_parser(
        "claims", help="Measure the word rules for risky claims on labelled sentences"
    )
    common(claims)
    claims.set_defaults(func=cmd_claims)


def cmd_claims(args: argparse.Namespace, console: Console) -> int:
    scores = measure_claims(load_claim_texts())
    if args.json:
        print(json.dumps([score.model_dump(mode="json") for score in scores], indent=2))
        return 0
    for score in scores:
        table = Table(
            title=f"{language_name(score.language)} (rules {score.rules}, "
            f"{score.ordinary} ordinary sentences)"
        )
        for column in ("Kind", "Risky", "Found", "False alarms", "Precision", "Recall"):
            table.add_column(column, justify="left" if column == "Kind" else "right")
        for row in (*score.categories, score.total):
            table.add_row(*_cells(row))
        console.print(table)
        for title, sentences in (("Missed", score.missed), ("False alarms", score.mistaken)):
            if sentences:
                console.print(f"{title}:")
                for sentence in sentences:
                    console.print(f"  - {escape(sentence)}")
    console.print(SAME_AUTHOR)
    return 0


def _cells(row: ClaimScore) -> tuple[str, ...]:
    return (
        row.category or "all",
        str(row.risky),
        str(row.found),
        str(row.false_alarms),
        f"{row.precision:.0%}",
        f"{row.recall:.0%}",
    )
