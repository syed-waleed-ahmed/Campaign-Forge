"""View models for the Streamlit app: plain data, no Streamlit import, unit-tested.

Everything the pages display is computed here: the workflow graph (Graphviz
DOT), table rows, plan previews, health information and the studio map. The
pages only lay these out. Health information never includes secret values,
only whether a key is set.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from markdown_it import MarkdownIt
from pydantic import ValidationError

from .. import __version__
from ..config import SECRET_FIELDS, Settings
from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact
from ..domain.brand import BrandProfile
from ..domain.sources import MAX_SOURCES, SourceBundle, SourceDocument
from ..exceptions import CampaignForgeError, ConfigurationError
from ..models import CampaignBrief
from ..orchestration.definition import WorkflowDefinition
from ..orchestration.state import RunRecord, RunSummary, StepState
from ..orchestration.store import RunPage
from ..orchestration.templates import BUILTIN_TEMPLATES
from ..providers.base import ModelClass
from ..providers.router import ProviderRouter
from ..tools.sources import source_document, text_document

# The workflow graph is drawn like a blueline, the one-colour proof a client signs before
# a job goes to press: ultramarine on white, steps filled in as they finish, red only for
# a failure. It sits on its own paper in both app themes. Every text colour holds at
# least 4.5:1 on its fill, and every outline and arrow at least 3:1 on the sheet.
PAPER = "#FFFFFF"
SHEET = "#F7F8FD"
INK = "#141A35"
ULTRAMARINE = "#2337C6"
WASH = "#DDE2FA"
MUTED = "#5C6280"
RULE = "#7D85A8"
CORRECTION = "#B4141E"
#: Edges from the run's inputs: most steps read the brief, so they are drawn in the
#: grey rule, thinner, and the order of the steps stands out.
INPUT_EDGE = RULE
GRAPH_FONT = "Archivo, Helvetica, sans-serif"


@dataclass(frozen=True)
class NodeStyle:
    """How one step status is drawn: fill, outline, text, DOT style and line width."""

    fill: str
    line: str
    text: str
    style: str = "filled"
    width: float = 1.2
    #: 2 draws a double outline: the step waits for someone to sign it off.
    peripheries: int = 1


#: Step status -> node style. The status is also written in the node, so colour is
#: never the only signal.
STATUS_STYLES: Mapping[str, NodeStyle] = {
    "planned": NodeStyle(PAPER, ULTRAMARINE, INK),
    "disabled": NodeStyle(SHEET, RULE, MUTED, "filled,dashed", 1.0),
    "pending": NodeStyle(PAPER, ULTRAMARINE, INK, "filled,dashed"),
    "running": NodeStyle(WASH, ULTRAMARINE, INK, width=2.6),
    "succeeded": NodeStyle(ULTRAMARINE, ULTRAMARINE, PAPER),
    "waiting_for_approval": NodeStyle(PAPER, ULTRAMARINE, INK, width=1.6, peripheries=2),
    "skipped": NodeStyle(SHEET, RULE, MUTED, "filled,dashed", 1.0),
    "failed": NodeStyle(PAPER, CORRECTION, CORRECTION, width=2.6),
    "cancelled": NodeStyle(SHEET, CORRECTION, MUTED, "filled,dashed"),
}

#: What the graph's marks mean, for the caption under it.
PLAN_LEGEND = (
    "Each box is a step, with its agent and whether a critic reviews it. Arrows show what "
    "each step reads; the thin grey ones come from the brief and your other inputs. Steps "
    "you skip are dashed."
)
RUN_LEGEND = (
    "Filled boxes have finished. A thick outline is running, a double outline waits for your "
    "approval, and a red outline failed or was cancelled. Dashed boxes were skipped or have "
    "not started."
)

#: An example brief, so a first-time visitor can run something immediately.
EXAMPLE_BRIEF = CampaignBrief(
    product_name="EcoSip Reusable Bottle",
    product_description=(
        "An insulated stainless-steel bottle that keeps drinks cold for 24 hours and hot for "
        "12. Leak-proof lid, lifetime warranty."
    ),
    target_audience="eco-conscious young professionals who hike at weekends",
    goal="drive summer sales",
    tone="fresh, energetic, practical",
    channels=["instagram", "tiktok", "email", "google ads"],
)


# --------------------------------------------------------------------------- #
# Studios (ADR-018): entry points that pre-select workflow templates
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Studio:
    id: str
    title: str
    description: str
    templates: tuple[str, ...]


STUDIOS: tuple[Studio, ...] = (
    Studio(
        "research",
        "Research Studio",
        "Evidence-backed competitor and market research, every cited claim fact-checked.",
        ("competitor-report", "full-campaign"),
    ),
    Studio(
        "strategy",
        "Strategy Studio",
        "A brand profile and positioning, a launch plan, or a full plan from research to "
        "channel mix.",
        ("brand-kit", "product-launch", "b2b-campaign", "full-campaign"),
    ),
    Studio(
        "content",
        "Content Studio",
        "Reviewed copy and channel content: ads, landing pages, product pages, email "
        "sequences, repurposed content, or the full set.",
        (
            "ad-pack",
            "landing-page",
            "ecommerce-campaign",
            "email-sequence",
            "content-repurpose",
            "full-campaign",
        ),
    ),
    Studio(
        "seo",
        "SEO Studio",
        "Keyword clusters (volumes only from your data), a content plan, a long-form "
        "article and an on-page audit.",
        ("seo-content-pack",),
    ),
    Studio(
        "creative",
        "Creative Studio",
        "Visual concepts and image prompts with a brand's visual style.",
        ("full-campaign", "brand-kit"),
    ),
    Studio(
        "social",
        "Social Studio",
        "A reviewed two-week social calendar built on the campaign's core copy.",
        ("social-calendar",),
    ),
    Studio(
        "analytics",
        "Analytics Studio",
        "Metrics computed from your campaign CSV, A/B tests with sample sizes, and a growth "
        "backlog ranked by ICE.",
        ("performance-review",),
    ),
)
STUDIOS_BY_ID: Mapping[str, Studio] = {s.id: s for s in STUDIOS}


# --------------------------------------------------------------------------- #
# Workflow graph
# --------------------------------------------------------------------------- #
def _quote(text: str) -> str:
    """A DOT string literal: backslashes and quotes escaped, newlines as DOT's ``\\n``."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _html(text: str) -> str:
    """Text for a Graphviz HTML-like label, with markup characters escaped."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _step_label(step_id: str, agent: str, extras: Sequence[str], status: str | None) -> str:
    """A step's HTML-like label: the step id in bold, its agent, flags and written status."""
    rows = [f"<B>{_html(step_id)}</B>", _html(agent)]
    if extras:
        rows.append(f"({_html(', '.join(extras))})")
    if status is not None:
        rows.append(f"[{_html(status.replace('_', ' '))}]")
    return "<" + "<BR/>".join(rows) + ">"


def dag_dot(definition: WorkflowDefinition, steps: Mapping[str, StepState] | None = None) -> str:
    """Graphviz DOT for a workflow, top to bottom: inputs as sheets, steps styled by status.

    Without ``steps`` (a plan preview) steps are "planned" or "disabled"; "planned" is
    not written in the node, since every step of a plan is.
    """
    lines = [
        "digraph workflow {",
        "  rankdir=TB;",
        f'  bgcolor="{SHEET}"; pad="0.3"; nodesep="0.3"; ranksep="0.45";',
        f'  node [shape=box, style="filled", fontname="{GRAPH_FONT}", fontsize=12, '
        f'fontcolor="{INK}", color="{ULTRAMARINE}", fillcolor="{PAPER}", margin="0.16,0.07"];',
        f'  edge [color="{ULTRAMARINE}", arrowsize=0.6, penwidth=0.9, '
        f'fontname="{GRAPH_FONT}", fontsize=11, fontcolor="{ULTRAMARINE}"];',
    ]
    referenced = {
        ref
        for s in definition.steps
        for ref in (*s.inputs.values(), *(c.source for c in s.when))
        if ref.startswith("input:")
    }
    bound_inputs = sorted(
        {ref.split(":", 1)[1] for ref in referenced}
        & (set(definition.inputs) | set(definition.optional_inputs))
    )
    # The brief and the other inputs head the sheet, like the brief on top of a job bag.
    heads = [_quote("input:" + name) for name in bound_inputs]
    for name, node in zip(bound_inputs, heads, strict=True):
        optional = name in definition.optional_inputs
        label = f"{name}{' (optional)' if optional else ''}"
        style = "filled,dashed" if optional else "filled"
        lines.append(
            f'  {node} [label={_quote(label)}, shape=note, style="{style}", fillcolor="{PAPER}"];'
        )
    if heads:
        lines.append(f"  {{ rank=source; {'; '.join(heads)}; }}")
    for step in definition.steps:
        if steps is not None and step.id in steps:
            status = steps[step.id].status.value
        else:
            status = "planned" if step.enabled else "disabled"
        extras = [
            name
            for name, present in (("review", step.review), ("optional", step.optional))
            if present
        ]
        written = None if status == "planned" else status
        label = _step_label(step.id, step.agent, extras, written)
        look = STATUS_STYLES.get(status, STATUS_STYLES["planned"])
        lines.append(
            f"  {_quote('step:' + step.id)} [label={label}, "
            f'fillcolor="{look.fill}", color="{look.line}", fontcolor="{look.text}", '
            f'style="{look.style}", penwidth={look.width}, peripheries={look.peripheries}];'
        )
    for step in definition.steps:
        data = set(step.inputs.values())
        sources = sorted(data | {f"step:{d}" for d in step.after})
        sources += sorted({c.source for c in step.when} - set(sources))
        for source in sources:
            if source.startswith("input:") and source.split(":", 1)[1] not in bound_inputs:
                continue
            only_condition = source not in data and any(c.source == source for c in step.when)
            if only_condition:
                attrs = ' [style=dashed, label="if"]'
            elif source.startswith("input:"):
                # Most steps read the brief: input edges stay quiet, so the order of the
                # steps stands out.
                attrs = f' [color="{INPUT_EDGE}", penwidth=0.7]'
            else:
                attrs = ""
            lines.append(f"  {_quote(source)} -> {_quote('step:' + step.id)}{attrs};")
    lines.append("}")
    return "\n".join(lines)


def graph_alt(definition: WorkflowDefinition, steps: Mapping[str, StepState] | None = None) -> str:
    """The workflow graph's text alternative: its steps in order and, for a run, their status.

    The table next to the graph carries every detail; this says what the picture shows.
    """
    order = ", ".join(s.id for s in definition.steps)
    text = f"Workflow graph of {definition.name}: {len(definition.steps)} steps, {order}."
    if steps is None:
        skipped = [s.id for s in definition.steps if not s.enabled]
        if skipped:
            text += f" Skipped: {', '.join(skipped)}."
    else:
        counts = Counter(
            steps[s.id].status.value if s.id in steps else "pending" for s in definition.steps
        )
        tally = ", ".join(f"{n} {status.replace('_', ' ')}" for status, n in counts.items())
        text += f" {tally}."
    return text + " The table below lists the same steps."


#: A code fence: three or more backticks or tildes, then the info string.
_FENCE = re.compile(r"(`{3,}|~{3,})(.*)")
#: An ATX heading after any block quote or list markers that hold it.
_HEADING = re.compile(r"((?:>[ \t]?|[-*+][ \t]+|\d{1,9}[.)][ \t]+)*)(#{1,6})(?=[ \t]|$)")


_MARKDOWN = MarkdownIt("commonmark").enable(["table", "strikethrough"])
_LINKED_IMAGE = re.compile(r"\[!\[([^\[\]]*)\]\([^()\n]*\)\]\(")
_IMAGE = re.compile(r"(?<!\\)((?:\\\\)*)!\[")


def link_images(markdown: str) -> str:
    """Markdown whose images are links, so that showing it loads nothing from other sites.

    Every ``![`` is escaped, except on lines that the parser reads as code or as text
    without an image. What it does not recognise is escaped too. An image inside a link
    leaves its text there, and the link keeps its target.
    """
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    harmless: set[int] = set()
    images: set[int] = set()
    for token in _MARKDOWN.parse("\n".join(lines)) if "![" in markdown else []:
        if token.map is None or token.type not in ("fence", "code_block", "inline"):
            continue
        found = any(
            child.type == "image" or (child.type == "text" and "![" in child.content)
            for child in token.children or ()
        )
        (images if found else harmless).update(range(*token.map))
    for number, line in enumerate(lines):
        if number not in harmless - images:
            lines[number] = _IMAGE.sub(r"\1\\![", _LINKED_IMAGE.sub(r"[\1](", line))
    return "\n".join(lines)


def shift_headings(markdown: str, levels: int) -> str:
    """Markdown with every ATX heading moved ``levels`` deeper (at most ``######``).

    A deliverable's own ``# Title`` would otherwise be as large as the page's title.
    A heading keeps its indentation and the quote or list markers before it. Fenced
    code is left alone (a fence closes only on a run of the same character at least as
    long as the one that opened it), and so is ``#tag`` text, which is not a heading.
    Images become links (:func:`link_images`).
    """
    out = []
    fence = ""
    for line in link_images(markdown).split("\n"):
        stripped = line.lstrip()
        indent = line[: len(line) - len(stripped)]
        found = _FENCE.match(stripped)
        if fence:
            if (
                found
                and found.group(1)[0] == fence[0]
                and len(found.group(1)) >= len(fence)
                and not found.group(2).strip()
            ):
                fence = ""
        elif found and not (found.group(1)[0] == "`" and "`" in found.group(2)):
            fence = found.group(1)
        elif len(indent.expandtabs(4)) < 4:
            heading = _HEADING.match(stripped)
            if heading:
                hashes = len(heading.group(2))
                line = (
                    indent
                    + heading.group(1)
                    + "#" * min(hashes + levels, 6)
                    + stripped[heading.end(2) :]
                )
        out.append(line)
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
def plan_rows(definition: WorkflowDefinition) -> list[dict[str, Any]]:
    """One row per step of a plan preview."""
    rows = []
    for step in definition.steps:
        conditions = "; ".join(
            f"{c.source}{'.' + c.path if c.path else ''} {c.op}"
            + ("" if c.value is None else f" {c.value!r}")
            for c in step.when
        )
        rows.append(
            {
                "step": step.id,
                "agent": step.agent,
                "runs": "yes" if step.enabled else "skipped by you",
                "optional": step.optional,
                "reviewed": f"by {step.review.critic} (>= {step.review.threshold:.2f})"
                if step.review
                else "",
                "needs approval": step.approval,
                "condition": conditions,
                "after": ", ".join(sorted(step.dependencies())),
            }
        )
    return rows


def step_rows(record: RunRecord) -> list[dict[str, Any]]:
    rows = []
    for step in record.definition.steps:
        state = record.steps[step.id]
        seconds = (
            (state.finished_at - state.started_at).total_seconds()
            if state.started_at and state.finished_at
            else None
        )
        rows.append(
            {
                "step": step.id,
                "agent": step.agent,
                "status": state.status.value,
                "tries": state.attempts,
                "review": None if state.review_score is None else round(state.review_score, 2),
                "seconds": None if seconds is None else round(seconds, 1),
                "detail": state.error or state.detail or "",
            }
        )
    return rows


def run_rows(runs: Iterable[RunSummary]) -> list[dict[str, Any]]:
    return [
        {
            "run": r.run_id,
            "workflow": r.workflow_id,
            "status": r.status.value,
            "calls": r.llm_calls,
            "tokens": r.usage.total_tokens,
            "updated": r.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for r in runs
    ]


def unreadable_notice(page: RunPage) -> str | None:
    """What to say about stored runs that the list cannot show, or ``None``."""
    if not page.unreadable:
        return None
    count = len(page.unreadable)
    noun, verb = ("run", "is") if count == 1 else ("runs", "are")
    return (
        f"{count} stored {noun} cannot be read and {verb} not in the list: "
        f"{', '.join(page.unreadable)}. The file may be damaged, or written by a newer version."
    )


def usage_summary(record: RunRecord) -> dict[str, Any]:
    usage = record.usage
    done = sum(1 for s in record.steps.values() if s.terminal)
    return {
        "model calls": record.llm_calls,
        "prompt tokens": usage.prompt_tokens,
        "completion tokens": usage.completion_tokens,
        "total tokens": usage.total_tokens,
        "usage complete": usage.complete,
        "steps finished": f"{done}/{len(record.steps)}",
    }


def claim_rows(artifact: Artifact) -> list[dict[str, Any]]:
    return [
        {
            "statement": c.statement,
            "basis": c.basis.value,
            "evidence": ", ".join(c.evidence_ids),
        }
        for c in artifact.claims
    ]


def evidence_rows(artifact: Artifact) -> list[dict[str, Any]]:
    return [
        {
            "id": e.id,
            "title": e.title or "",
            "source": e.source,
            "retrieved": e.retrieved_at.strftime("%Y-%m-%d %H:%M"),
            "excerpt": " ".join(e.excerpt.split())[:300],
        }
        for e in artifact.evidence
    ]


def provenance(artifact: Artifact) -> dict[str, Any]:
    by = artifact.produced_by
    return {
        "agent": by.agent_id,
        "agent version": by.agent_version,
        "prompt version": by.prompt_version,
        "provider": by.provider or "",
        "model": by.model or "",
        "fallback from": by.fallback_from or "",
        "tokens": artifact.usage.total_tokens,
    }


def agent_rows(registry: AgentRegistry) -> list[dict[str, Any]]:
    return [
        {
            "id": spec.id,
            "name": spec.name,
            "category": spec.category.value,
            "inputs": ", ".join(i.name if i.required else f"[{i.name}]" for i in spec.inputs),
            "output": spec.output_kind,
            "model class": spec.model_class.value,
            "tools": ", ".join(spec.allowed_tools),
            "enabled": registry.is_enabled(spec.id),
        }
        for spec in registry.specs()
    ]


# --------------------------------------------------------------------------- #
# Plans and inputs
# --------------------------------------------------------------------------- #
def template_ids(studio: Studio | None = None) -> list[str]:
    if studio is not None:
        return [t for t in studio.templates if t in BUILTIN_TEMPLATES]
    return list(BUILTIN_TEMPLATES)


def template_label(template_id: str) -> str:
    return f"{BUILTIN_TEMPLATES[template_id].name} ({template_id})"


def errors_of(exc: ValidationError) -> list[str]:
    """Readable messages from a validation error (field: message)."""
    return [f"{'.'.join(str(p) for p in e['loc']) or 'value'}: {e['msg']}" for e in exc.errors()]


def _parse_json(raw: bytes | str) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise CampaignForgeError(f"Not valid JSON: {exc}") from exc


def parse_brief_json(raw: bytes | str) -> CampaignBrief:
    """One brief from uploaded JSON (an object, or a list with exactly one object).

    Raises:
        CampaignForgeError: for invalid JSON or more than one brief.
        ValidationError: for an invalid brief.
    """
    data = _parse_json(raw)
    if isinstance(data, list):
        if len(data) != 1:
            raise CampaignForgeError(f"The file holds {len(data)} briefs; upload exactly one.")
        data = data[0]
    return CampaignBrief.model_validate(data)


def parse_brand_json(raw: bytes | str) -> BrandProfile:
    """A brand profile from uploaded JSON.

    Raises:
        CampaignForgeError: for invalid JSON.
        ValidationError: for an invalid profile.
    """
    return BrandProfile.model_validate(_parse_json(raw))


def user_sources(
    notes: str, files: Sequence[tuple[str, bytes]]
) -> tuple[SourceBundle | None, list[str]]:
    """Pasted notes and uploaded files as a source bundle, and what to tell the user.

    The messages name every file that could not be read and every source that is used
    only in part.
    """
    documents: list[SourceDocument] = []
    messages: list[str] = []
    if notes.strip():
        documents.append(text_document("notes", notes))
    for name, data in files:
        try:
            documents.append(source_document(name, data))
        except ConfigurationError as exc:
            messages.append(f"{exc} The run does not use this file.")
    for document in documents[:MAX_SOURCES]:
        if document.cut:
            messages.insert(
                0, f"{document.name} is too long: the run gets only the {document.cut}."
            )
    if len(documents) > MAX_SOURCES:
        unused = ", ".join(d.name for d in documents[MAX_SOURCES:])
        messages.append(f"A run takes {MAX_SOURCES} sources. Not used: {unused}.")
    if not documents:
        return None, messages
    return SourceBundle(documents=tuple(documents[:MAX_SOURCES])), messages


def split_terms(text: str) -> list[str]:
    """Comma- or newline-separated terms, trimmed and without blanks."""
    return [part.strip() for part in text.replace("\n", ",").split(",") if part.strip()]


# --------------------------------------------------------------------------- #
# Settings and health
# --------------------------------------------------------------------------- #
def health_rows(settings: Settings, router: ProviderRouter, *, mode: str) -> list[dict[str, str]]:
    """Configuration facts for display. Keys appear only as "set" or "not set"."""
    rows = [
        {"setting": "Campaign Forge version", "value": __version__},
        {"setting": "App mode", "value": mode},
        {"setting": "Provider", "value": router.global_provider},
        {"setting": "FREE_ONLY", "value": "on" if settings.free_only else "off"},
    ]
    for model_class in ModelClass:
        try:
            # The class default: a short answer never triggers cap-aware routing (ADR-035).
            route = router.resolve(model_class=model_class, output_tokens=1)
            value = f"{route.provider} / {route.model}"
        except CampaignForgeError as exc:
            value = f"not available: {exc}"
        rows.append({"setting": f"Model ({model_class.value})", "value": value})
    fallbacks = ", ".join(settings.fallback_provider_names) or "none"
    rows.append({"setting": "Fallback providers", "value": fallbacks})
    tools = ", ".join(settings.research_tool_names) or "none"
    rows.append({"setting": "Research tools", "value": tools})
    if mode in ("demo", "live"):
        where = "this browser session only (nothing on the server)"
        rows.append({"setting": "Storage", "value": where})
    else:
        kind = "SQLite" if settings.run_store == "sqlite" else "JSON"
        rows.append({"setting": "Run store", "value": f"{kind} ({settings.runs_location})"})
        rows.append({"setting": "Memory database", "value": str(settings.memory_db)})
    for name in SECRET_FIELDS:
        rows.append(
            {
                "setting": name.upper(),
                "value": "set" if settings.secret(name) else "not set",
            }
        )
    return rows
