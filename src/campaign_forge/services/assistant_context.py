"""What the assistant gets to know about a campaign for one question (ADR-062).

Code chooses it, within a fixed number of tokens: the brief, an overview and the fact sheet
always, what the user imported about the results, the texts that the question is about, and
the end of the conversation. So a long campaign costs no more than a short one, and a
question about one email does not send the landing page.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from ..agents.fields import content_text
from ..agents.parts import part_name
from ..domain.assistant import (
    AssistantTurn,
    CampaignQuestion,
    ContextBlock,
    StoredProposal,
    TurnState,
)
from ..domain.campaign import Setting
from ..domain.performance import (
    MEASURES,
    METRICS,
    SITE_MEASURES,
    TOTAL_SOURCES,
    VISIT_SOURCES,
    Limit,
    Metric,
    Source,
)
from ..security.untrusted import neutralise_markers
from .campaigns import CampaignView, Content, Deliverable
from .facts import FactLine
from .results import CampaignMetrics, Results, TargetResult
from .results_overlaps import Overlap
from .reviews import published

#: The question and all blocks together. The rules of the agent come on top.
MAX_CONTEXT_TOKENS = 4000
#: The most that each part takes. The texts get what the others leave.
_BRIEF_TOKENS, _OVERVIEW_TOKENS, _TALK_TOKENS = 1000, 600, 900
_FACTS_TOKENS = _RESULTS_TOKENS = 500
#: What the conversation leaves for the texts.
_KEPT_FOR_TEXTS = 500
#: A text with less room than this would say more about the cut than about the text.
_LEAST_TEXT_TOKENS = 120
#: The markers around a block.
_FRAME_TOKENS = 50
#: The turns that are told word for word. From then on every answer comes with a summary.
RECENT_TURNS = 3
#: Characters of one message, of one field of the brief, and of the source of a fact.
_LONGEST_MESSAGE, _LONGEST_FIELD, _LONGEST_SOURCE = 700, 1500, 120

BRIEF_LABEL, OVERVIEW_LABEL, FACTS_LABEL = "the brief", "the campaign", "the fact sheet"
RESULTS_LABEL, TALK_LABEL = "the results", "earlier in this conversation"
TEXT_LABEL = "text "
_CUT = "[cut here: it goes on]"

_WORD_RE = re.compile(r"\w+")
#: Words that say nothing about which text is meant.
_COMMON_WORDS = (
    "about also and any are can campaign change could does for from give has have how into its "
    "make more not our please should tell text texts than that the their them there these they "
    "this was what when where which who why will with would write you your"
)
_COMMON = frozenset(_COMMON_WORDS.split())
#: Words of a question about more than one text.
_ALL_TEXTS = frozenset({"texts", "all", "each", "every", "everything", "everywhere"})
_TITLE_WEIGHT, _OPEN_WEIGHT, _MOST_WORDS = 10, 8, 5

#: What the page Results calls the numbers.
_METRIC_NAMES: Mapping[Metric, str] = {
    "impressions": "impressions",
    "clicks": "clicks",
    "conversions": "conversions",
    "spend": "spend",
    "revenue": "revenue",
    "ctr": "click rate",
    "cvr": "conversion rate",
    "cpc": "cost per click",
    "cpa": "cost per conversion",
    "roas": "return on ad spend",
    "visits": "visits",
    "key_events": "key events",
    "key_events_per_visit": "key events per visit",
}
#: What only web analytics says.
_ON_THE_WEBSITE: frozenset[Metric] = frozenset({*SITE_MEASURES, "key_events_per_visit"})
#: What went to a service that gives totals.
_SENT_THERE: Mapping[Source, str] = {"buffer": "post", "brevo": "email"}
#: What the page Results says about the numbers of a service.
_LIMITS: Mapping[str, str] = {
    "sampled": "They are an estimate from a part of the data.",
    "withheld": "Small numbers were held back, so they can be too low.",
    "other_row": "Rare links were counted together, so they can be too low.",
    "cut": "Nothing from before {day} is in them.",
    "unfinished": "From {day} on it was still counting, so they can be too low.",
}

_NUMBER_RE = re.compile("([$\u20ac\u00a3]\\s?)?(\\d+(?:[.,]\\d+)*)(\\s?(?:%|[$\u20ac\u00a3]))?")
#: Whole numbers up to here are mostly counts and places, such as "3 emails" or "email 2".
_SMALL = 20


def tokens(text: str) -> int:
    """How many tokens a text has, on the safe side: English needs fewer, and in other
    scripts a character has more bytes."""
    return -(-len(text.encode("utf-8")) // 3)


def campaign_question(
    question: str,
    view: CampaignView,
    *,
    type_name: str,
    deliverables: Sequence[Deliverable],
    facts: Sequence[FactLine],
    results: Results,
    about: str | None,
    turns: Sequence[AssistantTurn],
    proposals: Sequence[StoredProposal],
) -> CampaignQuestion:
    """The question with everything the answer is written from."""
    answered = [turn for turn in turns if turn.state is TurnState.ANSWERED]
    room = MAX_CONTEXT_TOKENS - tokens(neutralise_markers(question))
    room -= _OVERVIEW_TOKENS + 5 * _FRAME_TOKENS
    brief = _clip(_brief(view), _BRIEF_TOKENS)
    room -= tokens(brief)
    sheet = _clip(_facts(question, facts), min(room, _FACTS_TOKENS))
    room -= tokens(sheet)
    numbers = _clip(_results(question, results), min(room, _RESULTS_TOKENS))
    room -= tokens(numbers)
    talk = _talk(answered, proposals, min(room - _KEPT_FOR_TEXTS, _TALK_TOKENS))
    texts = _texts(_ranked(question, view.content, about), room - tokens(talk))
    overview = _clip(
        _overview(view, type_name, deliverables, about, [block.label for block in texts]),
        _OVERVIEW_TOKENS,
    )
    blocks = [ContextBlock(label=BRIEF_LABEL, text=brief)]
    blocks.append(ContextBlock(label=OVERVIEW_LABEL, text=overview))
    if sheet:
        blocks.append(ContextBlock(label=FACTS_LABEL, text=sheet))
    blocks.append(ContextBlock(label=RESULTS_LABEL, text=numbers))
    blocks += texts
    if talk:
        blocks.append(ContextBlock(label=TALK_LABEL, text=talk))
    return CampaignQuestion(
        question=question, context=tuple(blocks), summarise=len(answered) >= RECENT_TURNS
    )


def unknown_numbers(answer: str, asked: CampaignQuestion) -> tuple[str, ...]:
    """The numbers in an answer that are neither in the campaign's data nor in the question.

    A model must not make up results. Code cannot tell what a number means, but it can tell
    that nothing in the campaign says it.
    """
    known = {
        _digits(match[2])
        for text in (asked.question, *(block.text for block in asked.context))
        for match in _NUMBER_RE.finditer(text)
    }
    found: dict[str, None] = {}
    for match in _NUMBER_RE.finditer(answer):
        digits = _digits(match[2])
        counts = not match[1] and not match[3] and digits.isdigit() and int(digits) <= _SMALL
        if digits not in known and not counts:
            found[match[0].strip()] = None
    return tuple(found)


def _digits(number: str) -> str:
    """The same number written in another way: ``1,000`` is ``1000`` and ``29.00`` is ``29``."""
    whole = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", number).replace(",", ".")
    return re.sub(r"\.0+$", "", whole)


# ---------------------------------------------------------------------- #
# The blocks
# ---------------------------------------------------------------------- #
def _brief(view: CampaignView) -> str:
    """Every field with the name and the value that a proposal can have for it."""
    lines = []
    for name, value in view.campaign.brief.model_dump(mode="json").items():
        if name == "channels":
            text = ", ".join(value)
        else:  # a key message can have a comma of its own
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines.append(f"{name}: {_shorten(text, _LONGEST_FIELD) if value else '(empty)'}")
    if tokens("\n".join(lines)) > _BRIEF_TOKENS:
        lines.sort(key=len)  # the end of the longest field is cut then, and no short one is lost
    return "\n".join(lines)


def _overview(
    view: CampaignView,
    type_name: str,
    deliverables: Sequence[Deliverable],
    about: str | None,
    shown: Sequence[str],
) -> str:
    campaign = view.campaign
    lines = [
        f"Campaign: {_one_line(campaign.name)}. Type: {type_name}. Status: {campaign.status.value}."
    ]
    days = {"First day": campaign.dates.start, "Last day": campaign.dates.end}
    if dates := [f"{name}: {day}." for name, day in days.items() if day]:
        lines.append(" ".join(dates))
    if view.brand is not None:
        lines.append(f"Brand: {_one_line(view.brand.profile.name)}.")
    if view.run is not None:
        reason = view.run.record.status_reason if view.run.record else view.run.error
        lines.append(f"Last run: {view.run.status}{f', {_one_line(reason)}' if reason else ''}.")
    lines.append("Texts (name: title, state):" if view.content else "No text is written yet.")
    for content in view.content:
        facts = [content.title, f"version {content.newest}, {content.version.origin.value}"]
        if content.item.id == about:
            facts.append("open on the user's page")
        if published(content.item):
            facts.append("approved" if content.approval else "not approved")
        if content.outdated:
            facts.append(f"written from {_older(content.outdated_by)}")
        if notes := len(content.notes()):
            facts.append(f"{notes} notes to check")
        if f"{TEXT_LABEL}{content.item.name}" not in shown:
            facts.append("not shown here")
        lines.append(f"- {content.item.name}: {', '.join(facts)}")
    there = {content.item.name for content in view.content}
    if missing := [d.name for d in deliverables if d.name not in there]:
        lines.append(f"Can be written, not there yet: {', '.join(missing)}")
    return "\n".join(lines)


def _older(settings: Sequence[Setting]) -> str:
    """``an older brief and brand``. The sources are more than one."""
    one = " and ".join(setting for setting in settings if setting != "sources")
    parts = [f"an older {one}"] if one else []
    return " and ".join([*parts, "older sources"] if "sources" in settings else parts)


def _facts(question: str, lines: Sequence[FactLine]) -> str:
    """The fact sheet, with what still has an older value. The facts that the question names
    come first, because a long sheet is cut."""
    asked = _words(question)
    told = []
    for line in sorted(lines, key=lambda line: not asked & _words(line.fact.label)):
        fact = line.fact
        more = []
        if fact.source:
            more.append(f"source: {_shorten(fact.source, _LONGEST_SOURCE)}")
        if fact.former:
            more.append(f"before: {_one_line(', '.join(fact.former))}")
        if old := [text.title for text in line.old] + ["the brief"] * (line.brief is not None):
            more.append(f"an older value is still in: {', '.join(old)}")
        told.append(f"{_one_line(fact.label)} ({fact.kind.value}): {_one_line(fact.value)}")
        told += [f"  {'; '.join(more)}"] if more else []
    return "\n".join(told)


def _results(question: str, results: Results) -> str:
    """What was measured, against the targets. What is missing is named, or the model would
    fill the gap. The channels that the question names come first, because a long list is cut.
    No sentence is about "the user": a model copies it into its answer to them."""
    targets = [f"- {_target(target)}" for target in results.targets]
    targets = ["Targets:", *targets] if targets else ["No targets are set."]
    if results.total is None or not results.days:  # also if they are just being deleted
        there_is_none = "There are no results yet: nothing has been imported on the page Results."
        return "\n".join([there_is_none, *targets])
    days = sorted(day.metrics.name for day in results.days)
    asked = any(entry.source != "file" for entry in results.imports)
    visits = [entry for entry in results.imports if entry.source in VISIT_SOURCES]
    lines = [
        f"From the imported {'files and services' if asked else 'files'}, {days[0]} to "
        f"{days[-1]}. Money is in the currency of the files. Numbers of single days and texts "
        "are on the page Results, not here."
    ]
    if visits:
        names = " and ".join(dict.fromkeys(_one_line(entry.name) for entry in visits))
        lines.append(
            f"Visits and key events are what {names} counted on the website. They are not part "
            "of the clicks and conversions that the channels report."
        )
        said = [_limit(limit) for source in results.limits for limit in source.limits]
        lines += [" ".join(["About the visits and key events:", *said])] if said else []
    lines += _totals(results)
    if skipped := sum(file.skipped for file in results.imports):
        lines.append(f"Rows of the files that could not be read and are not counted: {skipped}.")
    if any(day.channels < results.reporting for day in results.days):
        lines.append("Not every channel has numbers for every day.")
    metrics = [m for m in METRICS if visits or m not in _ON_THE_WEBSITE]
    lines += [_measured(results.total, metrics), *targets, "Channels:"]
    words = _words(question)
    channels = sorted(results.channels, key=lambda channel: not words & _words(channel.name))
    return "\n".join([*lines, *(f"- {_measured(channel, metrics)}" for channel in channels)])


def _totals(results: Results) -> list[str]:
    """What the numbers of single posts and emails are, and which of them may be there twice."""
    there = {entry.source: _one_line(entry.name) for entry in results.imports}
    names = {source: there[source] for source in TOTAL_SOURCES if source in there}
    if not names:
        return []
    kinds = [_SENT_THERE[source] for source in names]
    lines = [
        f"The numbers from {' and '.join(names.values())} are the totals of single "
        f"{' and '.join(f'{kind}s' for kind in kinds)} since each one went out, as they were when "
        f"somebody asked for them. A total stands on the day its {' or '.join(kinds)} went out."
    ]
    if results.overlaps:
        found = " ".join(_overlap(overlap) for overlap in results.overlaps)
        lines.append(
            f"Perhaps counted twice: {found} If both are about the same posts, their impressions "
            "and clicks are in the totals twice."
        )
    return lines


def _overlap(found: Overlap) -> str:
    here, there = _one_line(found.in_file), _one_line(found.channel)
    named = f"name {', '.join(found.tags)}" if found.tags else ""
    if here.casefold() == there.casefold():
        both = f", and both {named}" if named else ""
        return f"{there} has numbers from a file and from {_one_line(found.service)}{both}."
    return f"{here} in a file and {there} from {_one_line(found.service)} both {named}."


def _limit(limit: Limit) -> str:
    return _LIMITS[limit.kind].format(day=limit.day or "some day")


def _measured(row: CampaignMetrics, metrics: Sequence[Metric]) -> str:
    known, unknown = [], []
    for metric in metrics:
        value = getattr(row, metric)
        name = _METRIC_NAMES[metric]
        if value is None:
            unknown.append(name)
        else:
            known.append(f"{name} {_amount(metric, value)}")
    text = f"{_one_line(row.name)}: {', '.join(known)}."
    return f"{text} Unknown: {', '.join(unknown)}." if unknown else text


def _target(result: TargetResult) -> str:
    """Such as "clicks: target 500, measured 240, not met"."""
    limit = "at most" if result.at_most else "target"
    parts = [f"{limit} {_amount(result.metric, result.target)}"]
    if result.measured is not None:
        parts.append(f"measured {_amount(result.metric, result.measured)}")
    elif result.known is not None:
        without = ", ".join(_one_line(name) for name in result.missing)
        why = f"unknown for {without}" if without else "there can be more"
        parts.append(f"at least {_amount(result.metric, result.known)} ({why})")
    said = {"met": "met", "not_met": "not met", "no_data": "unknown whether it is met"}
    return f"{_METRIC_NAMES[result.metric]}: {', '.join(parts)}, {said[result.state]}"


def _amount(metric: Metric, value: float) -> str:
    """A number as the page Results writes it."""
    if metric in ("ctr", "cvr"):
        return f"{_plain(value * 100)}%"
    if metric in (*MEASURES, *SITE_MEASURES) and metric not in ("spend", "revenue"):
        return _plain(value)
    # A click for less than a cent is not free.
    return f"{value:,.4f}" if 0 < value < 0.1 else f"{value:,.2f}"


def _plain(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _ranked(question: str, contents: Sequence[Content], about: str | None) -> list[Content]:
    """The texts that the question is about, the best match first. All of them if it names
    none, or asks about all: a word that one of them has does not say that it is meant."""
    asked = _words(question)
    every = not _ALL_TEXTS.isdisjoint(_WORD_RE.findall(question.casefold()))
    ranked, named = [], False
    for place, content in enumerate(contents):
        title = _words(f"{content.title} {content.item.name.replace('_', ' ')}")
        score = _TITLE_WEIGHT * sum(_same(word, other) for word in asked for other in title)
        if content.item.id == about:
            score += _OPEN_WEIGHT
        named = named or score > 0
        inside = _words(content_text(content.version.artifact.data))
        score += min(len(asked & inside), _MOST_WORDS)
        ranked.append((-score, place, content))
    ranked.sort(key=lambda entry: entry[:2])
    return [content for score, _, content in ranked if score or every or not named]


def _words(text: str) -> set[str]:
    return {
        word for word in _WORD_RE.findall(text.casefold()) if len(word) > 2 and word not in _COMMON
    }


def _same(word: str, other: str) -> bool:
    """Whether two words are forms of one, such as "email" and "emails"."""
    return word == other or (
        min(len(word), len(other)) > 2
        and abs(len(word) - len(other)) < 3
        and (word.startswith(other) or other.startswith(word))
    )


def _texts(contents: Sequence[Content], room: int) -> list[ContextBlock]:
    """As many texts as fit, with the place of every field and what is to check."""
    blocks: list[ContextBlock] = []
    for content in contents:
        room -= _FRAME_TOKENS
        if room < _LEAST_TEXT_TOKENS:
            break
        lines = list(_lines(content.version.artifact.data))
        lines += [
            f'To check at {part_name(note.path)}: "{_one_line(note.quote)}". {note.message}'
            for note in content.notes()
        ]
        text = _clip("\n".join(lines), room)
        room -= tokens(text)
        blocks.append(ContextBlock(label=f"{TEXT_LABEL}{content.item.name}", text=text))
    return blocks


def _lines(data: Any, path: str = "") -> Iterator[str]:
    """Every field of a text on a line of its own: ``email 2, subject: ...``. The model gets no
    other name for it, because it writes to the user what it reads here."""
    if isinstance(data, Mapping):
        for name, value in data.items():
            yield from _lines(value, f"{path}.{name}" if path else str(name))
    elif isinstance(data, list):
        for number, value in enumerate(data):
            yield from _lines(value, f"{path}.{number}")
    elif data is not None and (text := _one_line(str(data))):
        yield f"{part_name(path)}: {text}"


def _talk(turns: Sequence[AssistantTurn], proposals: Sequence[StoredProposal], room: int) -> str:
    """The end of the conversation, after what is left of its beginning."""
    if not turns:
        return ""
    older = turns[:-RECENT_TURNS]
    summary = next((turn.summary for turn in reversed(turns) if turn.summary), "")
    parts = [f"Before that: {_one_line(summary)}"] if older and summary else []
    for turn in turns[-RECENT_TURNS:]:
        parts.append(f"User: {_shorten(turn.question)}")
        parts.append(f"Assistant: {_shorten(turn.answer)}")
        parts += [
            f"Proposed: {_proposed(proposal)} ({proposal.state.value})"
            for proposal in proposals
            if proposal.turn_id == turn.id
        ]
    # The newest messages matter most, so the oldest lines go first.
    while len(parts) > 1 and tokens("\n".join(parts)) > room:
        parts.pop(0)
    return _clip("\n".join(parts), room)


def _proposed(proposal: StoredProposal) -> str:
    change = proposal.change
    if change.kind == "change_brief":
        return "change of the brief: " + ", ".join(c.field for c in change.changes)
    if change.kind == "change_fact":
        return f"new value of {_one_line(change.label)}: {_one_line(change.new)}"
    if change.kind == "refine_text":
        return f"change of a text: {_shorten(change.instruction)}"
    return f"write {change.name}"


# ---------------------------------------------------------------------- #
# Room
# ---------------------------------------------------------------------- #
def _one_line(text: str) -> str:
    """No line of a text can pass for a line of this overview, or for the end of its frame."""
    return " ".join(neutralise_markers(text).split())


def _shorten(text: str, longest: int = _LONGEST_MESSAGE) -> str:
    line = _one_line(text)
    return line if len(line) <= longest else f"{line[:longest]}..."


def _clip(text: str, room: int) -> str:
    """``text`` within ``room`` tokens, cut between two words."""
    if not text or tokens(text) <= room:
        return text
    size = max(0, 3 * room - len(_CUT) - 1)
    kept = text.encode("utf-8")[:size].decode("utf-8", "ignore")
    return f"{kept.rpartition(' ')[0]}\n{_CUT}"
