"""What the optional fields of a brief ask of an agent (ADR-058).

Every agent declares the optional fields that it reads (``InputSpec.fields``), and the engine
gives it no others. The user's own words stay inside the framed brief. The sentences here
stand outside the frame, so they contain only text of this file and names from fixed lists.

A field that is not set adds nothing: such a brief gives the prompts it always gave.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from ..domain.brief import OBJECTIVES, OPTION_LABELS
from ..domain.language import base_language, language_name
from ..models import CampaignBrief

#: For the texts that people read.
WRITING = ("key_messages", "exclusions", "language")
#: For the texts that end with a call to action of their own.
SELLING = ("objective", *WRITING)
#: For the texts that are sent on a day of the campaign.
SCHEDULED = ("duration_weeks", *SELLING)


def writing_rules(
    brief: CampaignBrief,
    names: Collection[str] = tuple(OPTION_LABELS),
    *,
    for_the_team: Sequence[str] = (),
) -> str:
    """What a writer must do with the optional fields in ``names`` ("" when none is set).

    ``for_the_team``: the fields of its answer that are not published.
    """
    given = brief.given(names)
    rules = []
    if "objective" in given:
        action = OBJECTIVES[given["objective"]].action
        rules.append(f"The main call to action asks the reader to {action}.")
    if "key_messages" in given:
        rules.append(
            "Say every key message of the brief at least once in the whole result. Keep its "
            "words when they are in the language of the texts and fit the format; otherwise "
            "keep its exact meaning."
        )
    if "exclusions" in given:
        rules.append(
            "Never say what the brief lists under 'Must not be said', and do not use those words."
        )
    if "language" in given:
        rules.append(language_rule(given["language"], for_the_team))
    return "".join(f" {rule}" for rule in rules)


def language_rule(tag: str, for_the_team: Sequence[str] = ()) -> str:
    """The language of everything that is published. Keys and fixed values stay as they are."""
    name = language_name(tag)
    english = base_language(tag) == "en"
    return (
        f"Write every text value in {name}, the way a native speaker writes. Keep the JSON "
        "keys and fixed values such as platform, format and intent names as they are. Write "
        f"numbers, prices and dates in the usual form of {name}."
        + ("" if english else " The material above may be in English; your texts are not.")
        + (_in_english(for_the_team) if for_the_team and not english else "")
    )


def _in_english(names: Sequence[str]) -> str:
    quoted = " and ".join(f"'{name}'" for name in names)
    return f" Only the team reads the values of {quoted}: write those in English."
