"""Write the review sheet for the Italian word rules (a test fails when it is stale).

python scripts/export_italian_rules.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from campaign_forge.agents.claims.italian import READ_BY_A_SPEAKER, RULES, PhraseRule  # noqa: E402

TARGET = ROOT / "docs" / "ITALIAN_CLAIM_RULES.md"
_INTRO = """\
# Italian word rules: a sheet to read and correct

Campaign Forge reads every marketing text and notes phrases that need proof before they are
published, such as "clinically tested" or "save 40%". A note says what to check. It never says
that a phrase is allowed or forbidden, and it blocks nothing.

*Campaign Forge legge ogni testo e segnala le frasi che hanno bisogno di una prova.*

{state}

## What to do

Read each table and answer three questions. / *Per ogni tabella, tre domande:*

1. **Are the words right?** Is there a mistake in them, or a form that nobody uses?
   *Le parole sono giuste? C'\u00e8 un errore o una forma che nessuno usa?*
2. **Is something important missing?** How would an advertisement really say it?
   *Manca qualcosa? Come lo direbbe davvero una pubblicit\u00e0?*
3. **Would a harmless sentence be noted?** Then write that sentence down. The words count in every
   sentence, in upper and lower case, and only as whole words.
   *Una frase innocua verrebbe segnalata per errore? Scrivi la frase.*

"Leaves alone" is a harmless sentence with similar words that the rule must not touch. "-" means
that no such sentence came to mind; add one if you know one.

## When it is read

1. Correct the rules in `src/campaign_forge/agents/claims/italian.py`, and add the sentences that
   were found to `src/campaign_forge/evaluation/datasets/claims.json`.
2. Set `READ_BY_A_SPEAKER = True` in `italian.py`. This is the only switch.
3. Run `python scripts/export_italian_rules.py`, `campaign-forge claims` and the tests.

This page is written from the rules by that script, so change the rules and not this page.
"""
_STATE = {
    False: "The rules for Italian are written, but **they are switched off** until someone who "
    "speaks Italian\nwell has read this page. Until then the app says that Italian texts are not "
    "checked.\n\n*Le regole per l'italiano sono spente finch\u00e9 una persona che parla bene "
    "l'italiano non ha letto\nquesta pagina.*",
    True: "Someone who speaks Italian well has read these rules, and **they are in use**.\n\n"
    "*Una persona che parla bene l'italiano ha letto queste regole: sono in uso.*",
}
_TITLES = {
    "health": ("Health", "Salute"),
    "finance": ("Money", "Denaro"),
    "environmental": ("Environment", "Ambiente"),
    "superlative": ("Absolute claims", "Affermazioni assolute"),
    "price": ("Price reductions", "Riduzioni di prezzo"),
    "scarcity": ("Time and stock", "Tempo e disponibilit\u00e0"),
    "reviews": ("Customers, ratings and awards", "Clienti, voti e premi"),
}


def sheet() -> str:
    """The page as Markdown."""
    parts = [_INTRO.format(state=_STATE[READ_BY_A_SPEAKER])]
    number = 0
    for category in dict.fromkeys(rule.category for rule in RULES):
        english, italian = _TITLES[category]
        rows = []
        for rule in (rule for rule in RULES if rule.category == category):
            number += 1
            rows.append(_row(number, rule))
        parts.append(
            f"## {english} / *{italian}*\n\n"
            "| No. | Words | They mean | Finds | Leaves alone |\n| --- | --- | --- | --- | --- |\n"
            + "\n".join(rows)
            + "\n"
        )
    return "\n".join(parts)


def _row(number: int, rule: PhraseRule) -> str:
    leaves = f"{rule.leaves}<br>*{rule.leaves_english}*" if rule.leaves else "-"
    return (
        f"| {number} | {rule.forms} | {rule.meaning} | {rule.finds}<br>*{rule.finds_english}* | "
        f"{leaves} |"
    )


def main() -> None:
    TARGET.write_text(sheet(), encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(ROOT)} ({len(RULES)} rules).")


if __name__ == "__main__":
    main()
