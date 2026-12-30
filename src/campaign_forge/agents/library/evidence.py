"""Evidence-backed research (ADR-005, ADR-029): plan, retrieve, synthesise.

1. **Plan.** The model proposes up to two search queries, as a structured
   ``ResearchPlan``. It never proposes URLs.
2. **Retrieve.** Code runs those queries on the search tools this agent is
   allowed to use (``RunContext.search``, which is allowlisted and budgeted).
   User-supplied sources are added as evidence. They come first, and none is left
   out: together they have a part of the request to themselves, which they share.
3. **Synthesise.** The model writes findings that cite evidence ids. The output
   contract validates every cited id against what was actually retrieved, so an
   invented citation is a repair error.

If no evidence is available (no tools configured, and no sources supplied), the
agent works in labeled **assumptions mode**, where external claims are
impossible.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ...core.agent import AgentOutput
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.provenance import Evidence
from ...domain.sources import Room, SourceBundle
from ...providers.base import CompletionRequest
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ...tools.sources import bundle_evidence
from ..schemas import ResearchPlan
from .common import OPTIONAL_SOURCES, StructuredAgent, fit_documents, framed_brief

#: Search tools research agents may use, if configured.
RESEARCH_TOOLS = ("wikipedia", "tavily", "offline_search")
MAX_QUERIES = 2
RESULTS_PER_QUERY = 3
#: How many entries one request has. All sources of the user count first, and at least the
#: results of one search follow.
MAX_EVIDENCE = 8
#: Characters of a search result.
EXCERPT_CHARS = 700
#: What a request has of the user's sources: 6,000 bytes are about 2,000 tokens by the
#: estimate of a provider, which leaves room on a free tier that takes 8,000 for a request
#: with its answer. An entry says where a source is from.
SOURCE_ROOM = Room(limit=6000, origin=True)
SOURCES = OPTIONAL_SOURCES.model_copy(update={"room": SOURCE_ROOM})

ASSUMPTIONS_RULES = (
    "No research evidence is available for this run. Label every finding "
    '"user_provided" if it restates the brief, otherwise "model_assumption", with no '
    "evidence_ids. Do not cite statistics, studies, or named sources."
)
EVIDENCE_RULES = (
    "Use the research evidence above. For each finding: if the evidence supports it, set "
    'basis to "external_source" and list the supporting ids in evidence_ids (for example '
    '["ev-0123456789ab"]); if it restates the brief or the user\'s own documents, use '
    '"user_provided"; otherwise "model_assumption". Cite ONLY ids that appear in the '
    "evidence. Never invent ids, statistics or sources."
)
#: The rules when the user gave sources. A finding keeps saying that the user brought it, and
#: names the source, so the reader can look it up.
SOURCE_RULES = (
    "Use the research evidence above. The entries marked (user source) were chosen for this "
    "campaign, so read them first. For each finding: if an entry supports it, list the "
    'supporting ids in evidence_ids (for example ["ev-0123456789ab"]) and set basis to '
    '"user_provided" for a user source or "external_source" for a web entry; if it only '
    'restates the brief, use "user_provided" with no ids; otherwise "model_assumption". Cite '
    "ONLY ids that appear in the evidence. Never invent ids, statistics or sources."
)
#: Looks like the start of an entry, in the text of a source: a pasted report has such ids.
_ENTRY_ID_RE = re.compile(r"\[(ev-[0-9a-f]{12})\]")


def no_entry_ids(text: str) -> str:
    """``text`` of a source for a request that lists evidence by id: an id in it is put in
    round brackets, so that it cannot pass for the start of another entry."""
    return _ENTRY_ID_RE.sub(r"(\1)", text)


@dataclass(frozen=True)
class Gathered:
    """What the research reads."""

    evidence: list[Evidence]
    #: Each user source as it goes into the request, by the id of its evidence: the line
    #: that names it, and what is read of its text.
    user_texts: Mapping[str, str] = field(default_factory=dict)
    #: Step notes about the sources that are cut.
    cuts: tuple[str, ...] = ()


def evidence_block(found: Gathered) -> str:
    """Evidence for the prompt: id, origin and excerpt, framed as untrusted data."""
    lines = []
    for item in found.evidence:
        if item.id in found.user_texts:
            lines.append(f"[{item.id}] (user source) {no_entry_ids(found.user_texts[item.id])}")
        else:
            excerpt = " ".join(item.excerpt.split())[:EXCERPT_CHARS]
            lines.append(f"[{item.id}] (web) {item.title} - {item.source}\n{excerpt}")
    return frame_untrusted("\n\n".join(lines), label="research evidence")


class EvidenceResearchAgent(StructuredAgent):
    """A structured agent that gathers evidence before it writes."""

    #: What the agent is researching (used in the plan prompt).
    research_goal: ClassVar[str]

    def gather(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> Gathered:
        given: dict[str, Evidence] = {}
        texts: dict[str, str] = {}
        cuts: tuple[str, ...] = ()
        if "sources" in inputs:
            bundle = inputs["sources"].as_model(SourceBundle)
            read, cuts = fit_documents(bundle.documents, SOURCE_ROOM)
            records = bundle_evidence(bundle, [text for _, text in read])
            for item, (name, text) in zip(records, read, strict=True):
                given[item.id], texts[item.id] = item, f"{name}\n{text}"
            ctx.evidence.add(given.values())
        found: dict[str, Evidence] = {}
        if ctx.search_tools(self.spec):
            for query in self._plan(inputs, ctx).queries[:MAX_QUERIES]:
                for item in ctx.search(self.spec, query, limit=RESULTS_PER_QUERY):
                    if item.id not in given:
                        found.setdefault(item.id, item)
        room = max(MAX_EVIDENCE - len(given), RESULTS_PER_QUERY)
        return Gathered([*given.values(), *list(found.values())[:room]], texts, cuts)

    def _plan(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> ResearchPlan:
        system = with_untrusted_policy(
            "You are a research planner. You turn a research goal into short web-search "
            "queries. Respond with a single valid JSON object."
        )
        user = (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"Research goal: {self.research_goal}\n"
            f"Task: propose 1-{MAX_QUERIES} concise search queries (3-8 words each) that would "
            "find factual background. Do not include URLs.\n\n"
            'Return ONLY a JSON object: {"queries": ["...", "..."]}'
        )
        request = CompletionRequest.from_prompts(system, user, metadata={"phase": "plan"})
        return ctx.complete_structured(self.spec, request, ResearchPlan).value

    def extra_context(
        self, inputs: Mapping[str, Artifact], evidence: list[Evidence]
    ) -> dict[str, Any]:
        """Additional validation context for the synthesis contract."""
        return {}

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        found = self.gather(inputs, ctx)
        evidence = found.evidence
        if evidence:
            rules = SOURCE_RULES if found.user_texts else EVIDENCE_RULES
            extra = f"\n\nResearch evidence:\n{evidence_block(found)}\n\n{rules}"
            mode_note = f"evidence mode: {len(evidence)} source(s) available"
        else:
            extra = f"\n\n{ASSUMPTIONS_RULES}"
            mode_note = "assumptions mode: no research evidence was available"
        context = {"evidence_ids": {e.id for e in evidence}, **self.extra_context(inputs, evidence)}
        output = self.produce(
            inputs,
            ctx,
            extra=extra,
            evidence=evidence,
            validation_context=context,
            notes=(mode_note, *found.cuts),
        )
        cited = len(output.artifact.evidence)
        if evidence:
            output = output.model_copy(
                update={"notes": (*output.notes, f"{cited} source(s) cited in the findings")}
            )
        return output
