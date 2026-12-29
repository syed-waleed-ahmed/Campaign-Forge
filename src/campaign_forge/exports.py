"""Run exports: Markdown, JSON and HTML downloads.

* **Markdown:** the run's final report when it has one, otherwise every output
  rendered in turn, followed by the run's metadata.
* **JSON:** the complete run record (definition, inputs, steps, artifacts with
  their claims and evidence, usage). A run record never contains secrets: keys
  live only in settings.
* **HTML:** the Markdown rendered by ``markdown-it-py`` with **raw HTML
  disabled**, so model-written text cannot inject markup or scripts. Link
  targets are validated by markdown-it, which refuses ``javascript:`` and
  similar schemes. An image becomes a link, so opening the page loads nothing
  from other sites.

Simulated runs (the offline demo responder) are labeled SIMULATED in every format. What a
model wrote says so: in words, and in HTML and JSON also in a form for machines (ADR-057).
"""

from __future__ import annotations

import html
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

from .agents.fields import prose
from .agents.schemas import MODELS_BY_KIND, REPORT_KIND
from .domain.artifacts import Artifact
from .domain.brief import OPTION_LABELS, option_text
from .domain.campaign import BriefDraft, ContentVersion, ReviewStatus
from .domain.origin import BY_A_MODEL, BY_BOTH, source_type, written_by
from .domain.refine import OPTIONS_KIND, TextOptions
from .orchestration.state import RunRecord

SIMULATED_NOTICE = (
    "SIMULATED: this run used the offline demo responder, not a real model. The content is "
    "illustrative only."
)

_STYLE = (
    "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;max-width:52rem;"
    "margin:2rem auto;padding:0 1rem;line-height:1.55;color:#1f2328;background:#fff}"
    "h1,h2,h3{line-height:1.25}table{border-collapse:collapse;margin:1rem 0}"
    "th,td{border:1px solid #d0d7de;padding:.35rem .6rem;text-align:left;vertical-align:top}"
    "code,pre{background:#f6f8fa;border-radius:4px}pre{padding:.75rem;overflow-x:auto}"
    ".notice{border:1px solid #d4a72c;background:#fff8c5;padding:.6rem .9rem;border-radius:6px}"
    "footer{color:#59636e;font-size:.9rem;margin-top:2rem}"
)


def is_simulated(record: RunRecord) -> bool:
    """Whether any of the run's model calls were answered by the simulated provider."""
    return any(event.data.get("provider") == "fake" for event in record.events) or any(
        artifact.produced_by.provider == "fake" for artifact in record.artifacts.values()
    )


def artifact_markdown(artifact: Artifact) -> str:
    """Render any artifact as Markdown.

    In order: the contract's ``to_markdown()``; a ``markdown`` or ``text`` field (reports
    and v1 text payloads); the contract's ``digest()``; a bullet list; JSON.
    """
    if artifact.kind == OPTIONS_KIND:
        return _options_markdown(artifact.as_model(TextOptions))
    model = MODELS_BY_KIND.get(artifact.kind)
    value: Any = artifact.as_model(model) if model is not None else None
    to_markdown = getattr(value, "to_markdown", None)
    if callable(to_markdown):
        return str(to_markdown())
    data = artifact.data
    for key in ("markdown", "text"):
        if isinstance(data.get(key), str):
            return str(data[key])
    digest = getattr(value, "digest", None)
    if callable(digest):
        return str(digest())
    if len(data) == 1:
        (only,) = data.values()
        if isinstance(only, list) and all(isinstance(item, str) for item in only):
            return "\n".join(f"- {item}" for item in only)
    return "```json\n" + json.dumps(data, indent=2, ensure_ascii=True) + "\n```"


def _options_markdown(found: TextOptions) -> str:
    """Each option in full. It is a text, or a part with fields such as an email."""
    parts = []
    for number, option in enumerate(found.options, 1):
        parts.append(f"### Option {number}")
        fields = option if isinstance(option, Mapping) else {"": option}
        for name, value in fields.items():
            text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            label = f"**{name.replace('_', ' ').capitalize()}:** " if name else ""
            parts.append(label + prose(text))
    return "\n\n".join(parts)


def _title(record: RunRecord) -> str:
    return f"{record.definition.name} - run {record.run_id}"


def _metadata(record: RunRecord) -> str:
    usage = record.usage
    tokens = f"{usage.total_tokens}" + ("" if usage.complete else " (partly unreported)")
    return (
        f"Workflow: {record.definition.id}@{record.definition.version} | Run: {record.run_id} | "
        f"Status: {record.status.value} | Model calls: {record.llm_calls} | Tokens: {tokens} | "
        f"Created: {record.created_at:%Y-%m-%d %H:%M} UTC"
    )


def run_markdown(record: RunRecord) -> str:
    """The run as one Markdown document."""
    outputs = record.outputs()
    report = next((a for a in outputs.values() if a.kind == REPORT_KIND), None)
    parts: list[str] = []
    if is_simulated(record):
        parts.append(f"> {SIMULATED_NOTICE}")
    if report is not None:
        parts.append(artifact_markdown(report).strip())
    else:
        final = outputs.get("final_brief")
        if final is not None:
            parts.append(artifact_markdown(final).strip())
        else:
            parts.append(f"# {_title(record)}")
            for name, artifact in outputs.items():
                title = name.replace("_", " ").title()
                parts.append(f"## {title}\n\n{artifact_markdown(artifact)}")
            if not outputs:
                parts.append("_This run produced no outputs._")
    parts.append(f"---\n\n{_metadata(record)}")
    return "\n\n".join(parts) + "\n"


def run_json(record: RunRecord) -> str:
    """The complete run record as JSON, with a top-level ``simulated`` flag."""
    payload = {"simulated": is_simulated(record), "run": record.model_dump(mode="json")}
    return json.dumps(payload, indent=2, ensure_ascii=True)


def markdown_to_html(markdown: str) -> str:
    """Render Markdown to an HTML fragment with raw HTML disabled (safe for model text)."""
    renderer = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    renderer.add_render_rule("image", _image_as_link)
    return str(renderer.render(markdown))


def _image_as_link(
    renderer: RendererHTML,
    tokens: Sequence[Token],
    index: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    """An image as a link to it, so the page loads nothing. In a link: only its text."""
    text = renderer.renderInlineAsText(tokens[index].children, options, env)
    if sum(t.nesting for t in tokens[:index] if t.type in ("link_open", "link_close")):
        return html.escape(text)
    source = str(tokens[index].attrGet("src") or "")
    return f'<a href="{html.escape(source)}">{html.escape(text or source)}</a>'


def run_html(record: RunRecord) -> str:
    """The run as a standalone HTML page (no scripts, no external resources)."""
    markdown = run_markdown(record)
    if is_simulated(record):
        # The notice gets its own styled box; drop the Markdown quote that carries it.
        markdown = markdown.replace(f"> {SIMULATED_NOTICE}\n\n", "", 1)
        notice = f'<p class="notice">{html.escape(SIMULATED_NOTICE)}</p>\n'
    else:
        notice = ""
    return _page(_title(record), notice, markdown_to_html(markdown), "" if notice else BY_A_MODEL)


def _page(title: str, notice: str, body: str, origin: str) -> str:
    """``origin`` is the term of :mod:`.domain.origin` for the text, or empty."""
    source = f'<meta name="digital-source-type" content="{origin}">\n' if origin else ""
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta name="generator" content="Campaign Forge">\n{source}'
        f"<title>{html.escape(title)}</title>\n<style>{_STYLE}</style>\n</head>\n"
        f"<body>\n{notice}{body}"
        "<footer>Exported by Campaign Forge.</footer>\n</body>\n</html>\n"
    )


# --------------------------------------------------------------------------- #
# Campaigns
# --------------------------------------------------------------------------- #
SIMULATED_CONTENT = (
    "SIMULATED: the offline demo responder wrote some of these texts, not a real model. They "
    "are illustrative only."
)


_APPROVAL = {
    None: "",
    ReviewStatus.APPROVED: ". Approved.",
    ReviewStatus.DRAFT: ". Not approved.",
}


@dataclass(frozen=True)
class ExportedText:
    """One deliverable in a campaign export, in its newest version."""

    name: str
    title: str
    version: ContentVersion
    #: ``None``: it is not for publishing, so it needs no approval.
    review: ReviewStatus | None = None


@dataclass(frozen=True)
class CampaignExport:
    """A campaign's brief and content, to be written as Markdown, HTML or JSON."""

    name: str
    brief: BriefDraft
    texts: tuple[ExportedText, ...]
    exported_at: datetime

    @property
    def simulated(self) -> bool:
        return any(text.version.simulated for text in self.texts)

    def _parts(self) -> list[tuple[str, str | None]]:
        """The document in Markdown, in parts, each with its language if the brief names one."""
        brief = self.brief
        rows = [
            ("Product", brief.product_name),
            ("Description", brief.product_description),
            ("Audience", brief.target_audience),
            ("Goal", brief.goal),
            ("Tone", brief.tone),
            ("Channels", ", ".join(brief.channels)),
        ]
        for name, label in OPTION_LABELS.items():
            if value := option_text(name, getattr(brief, name)):
                rows.append((label, value if isinstance(value, str) else "; ".join(value)))
        listed = "\n".join(f"- **{label}:** {_line(value) or '-'}" for label, value in rows)
        parts: list[tuple[str, str | None]] = [
            (f"# {_line(self.name)}\n\n## Brief\n\n{listed}", None)
        ]
        for text in self.texts:
            artifact = text.version.artifact
            parts += [
                (f"## {text.title}", None),
                (artifact_markdown(artifact), artifact.language),
                (
                    f"_Version {text.version.number} of "
                    f"{text.version.created_at:%Y-%m-%d %H:%M} UTC, written by "
                    f"{_line(written_by(text.version))}{_APPROVAL[text.review]}_",
                    None,
                ),
            ]
        parts.append((f"---\n\nExported on {self.exported_at:%Y-%m-%d %H:%M} UTC", None))
        return parts

    def markdown(self) -> str:
        notice = f"> {SIMULATED_CONTENT}\n\n" if self.simulated else ""
        return notice + "\n\n".join(text for text, _ in self._parts()) + "\n"

    def html(self) -> str:
        """A standalone page without scripts or anything loaded from elsewhere."""
        notice = f'<p class="notice">{html.escape(SIMULATED_CONTENT)}</p>\n'
        body = "".join(
            f'<section lang="{html.escape(language)}">\n{markdown_to_html(text)}</section>\n'
            if language
            else markdown_to_html(text)
            for text, language in self._parts()
        )
        terms = {source_type(text.version) for text in self.texts} - {""}
        origin = "" if not terms else BY_A_MODEL if terms == {BY_A_MODEL} else BY_BOTH
        return _page(self.name, notice if self.simulated else "", body, origin)

    def json(self) -> str:
        """The data of every text, with its claims, its evidence and who wrote it."""
        payload = {
            "simulated": self.simulated,
            "exported_at": self.exported_at.isoformat(),
            "campaign": {"name": self.name, "brief": self.brief.model_dump(mode="json")},
            "content": [
                {
                    "name": text.name,
                    "title": text.title,
                    "version": text.version.number,
                    "origin": text.version.origin.value,
                    "written_by": written_by(text.version),
                    "digital_source_type": source_type(text.version) or None,
                    "simulated": text.version.simulated,
                    "review": text.review,
                    "created_at": text.version.created_at.isoformat(),
                    **text.version.artifact.model_dump(
                        mode="json",
                        include={"kind", "data", "claims", "evidence", "produced_by", "language"},
                    ),
                }
                for text in self.texts
            ],
        }
        return json.dumps(payload, indent=2, ensure_ascii=True)


def _line(text: str) -> str:
    """Text of the user on one line, so that it cannot start a heading or a list of its own."""
    return " ".join(text.split())


__all__ = [
    "SIMULATED_CONTENT",
    "SIMULATED_NOTICE",
    "CampaignExport",
    "ExportedText",
    "artifact_markdown",
    "is_simulated",
    "markdown_to_html",
    "run_html",
    "run_json",
    "run_markdown",
]
