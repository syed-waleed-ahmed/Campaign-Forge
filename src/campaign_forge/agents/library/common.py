"""Shared machinery of the agent library.

:class:`StructuredAgent` implements the whole agent contract once:

1. Build the prompt: framed context (brief, upstream digests), the task, any
   reviewer feedback, and the required JSON shape.
2. Call the model through ``RunContext.complete_structured``. That call is
   budgeted and routed, and it repairs malformed or rule-breaking output a
   bounded number of times.
3. Wrap the validated payload in an artifact with provenance: producing agent,
   provider and model, any fallback, token usage, and labeled claims.

A concrete agent supplies only its spec, its role, its task and its output
model. Its prompt text is its own, not a copy of another agent's.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar

from pydantic import BaseModel

from ...core.agent import AgentCategory, AgentLimits, AgentOutput, AgentSpec, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact, ProducedBy
from ...domain.brand import BRAND_KIND, BrandProfile
from ...domain.provenance import Claim, Evidence
from ...domain.refine import CHANGE_INPUT, CHANGE_KIND
from ...domain.review import (
    PREVIOUS_DRAFT_INPUT,
    REVIEW_FEEDBACK_INPUT,
    REVIEW_KIND,
    ReviewResult,
)
from ...domain.sources import (
    SOURCES_KIND,
    Room,
    SourceBundle,
    SourceDocument,
    readings,
    shares,
)
from ...domain.usage import TokenUsage
from ...models import CampaignBrief
from ...providers.base import CompletionRequest, CompletionResponse, ModelClass
from ...security.untrusted import frame_untrusted, neutralise_markers, with_untrusted_policy
from ..brief_rules import writing_rules
from ..claims import checked_as, why_unchecked
from ..fields import BANNED_TERMS, FOR_THE_TEAM, MAY_REPEAT, content_text
from ..repeats import repeatable, repeats_in
from ..schemas import (
    AUDIENCE_KIND,
    BRIEF_KIND,
    CONTENT_KINDS,
    CORE_COPY_KIND,
    KEYWORDS_KIND,
    MODELS_BY_KIND,
    POSITIONING_KIND,
    SEO_PLAN_KIND,
    rule_flags,
)
from .refine import (
    PART_EDIT,
    PROMPT_VERSION,
    TASK,
    PartAnswer,
    change_request,
    part_shape,
)

_WHAT_AND_WHY = ("product_name", "product_description", "target_audience", "goal")


def _brief(*more: str, required: bool = True) -> InputSpec:
    return InputSpec(
        name="brief", kind=BRIEF_KIND, required=required, fields=(*_WHAT_AND_WHY, *more)
    )


# How much of the brief an agent reads (ADR-051). When only the channels change, the work of
# an agent that does not read them still holds, so choose the smallest one that is enough.
BRIEF = _brief("tone", "channels")
BRIEF_WITH_TONE = _brief("tone")
BRIEF_WITH_CHANNELS = _brief("channels")
BRIEF_WITHOUT_STYLE = _brief()
OPTIONAL_BRIEF = _brief("tone", "channels", required=False)
OPTIONAL_BRIEF_WITH_TONE = _brief("tone", required=False)


def with_options(brief: InputSpec, *options: str) -> InputSpec:
    """``brief`` with the optional fields that the agent reads as well (ADR-058)."""
    return brief.model_copy(update={"fields": (*(brief.fields or ()), *options)})


AUDIENCE = InputSpec(name="audience", kind=AUDIENCE_KIND)
OPTIONAL_AUDIENCE = InputSpec(name="audience", kind=AUDIENCE_KIND, required=False)
POSITIONING = InputSpec(name="positioning", kind=POSITIONING_KIND)
OPTIONAL_POSITIONING = InputSpec(name="positioning", kind=POSITIONING_KIND, required=False)
COPY = InputSpec(name="copy", kind=CORE_COPY_KIND)
OPTIONAL_COPY = InputSpec(name="copy", kind=CORE_COPY_KIND, required=False)
KEYWORDS = InputSpec(name="keywords", kind=KEYWORDS_KIND)
OPTIONAL_KEYWORDS = InputSpec(name="keywords", kind=KEYWORDS_KIND, required=False)
OPTIONAL_BRAND = InputSpec(name="brand", kind=BRAND_KIND, required=False)
_FEEDBACK = InputSpec(name=REVIEW_FEEDBACK_INPUT, kind=REVIEW_KIND, required=False)
_CHANGE = InputSpec(name=CHANGE_INPUT, kind=CHANGE_KIND, required=False)

#: Characters of the version under revision that go into one request.
MAX_DRAFT_CHARS = 6000
#: Characters of the user's own documents that go into one request of an agent that reads
#: them as one text. An agent that shares its room among them declares a ``Room``.
MAX_SOURCE_CHARS = 6000
OPTIONAL_SOURCES = InputSpec(name="sources", kind=SOURCES_KIND, required=False)

JSON_ONLY = "Respond with a single valid JSON object and nothing else."

#: What is written in the language of the brief. Everything else is for the team: English.
_IN_LANGUAGE = CONTENT_KINDS | {KEYWORDS_KIND, SEO_PLAN_KIND}


def product_rule(source: str) -> str:
    """What a writer may say about the product. The critic asks the same of the finished text.

    Research names problems that the product does not solve, and a writer likes to solve them:
    from "bottles leak in the bag" came a bottle that is "100% leak-proof".
    """
    return (
        f"What the product is, does and promises comes only from {source}. A benefit may say what "
        "a given fact means for the reader, but it adds no new property, guarantee or test. Do "
        "not say that the product solves a problem of the audience if no given fact shows it."
    )


def make_spec(
    agent_id: str,
    name: str,
    description: str,
    *,
    category: AgentCategory,
    inputs: tuple[InputSpec, ...],
    output_kind: str,
    capabilities: tuple[str, ...],
    rubric: tuple[str, ...] = (),
    max_tokens: int = 900,
    model_class: ModelClass = ModelClass.STANDARD,
    reviewable: bool = False,
    prompt_version: str = "1",
    allowed_tools: tuple[str, ...] = (),
    max_calls: int = 4,
) -> AgentSpec:
    if reviewable:
        draft = InputSpec(name=PREVIOUS_DRAFT_INPUT, kind=output_kind, required=False)
        inputs = (*inputs, _FEEDBACK, draft, _CHANGE)
    return AgentSpec(
        id=agent_id,
        name=name,
        description=description,
        category=category,
        capabilities=capabilities,
        inputs=inputs,
        output_kind=output_kind,
        model_class=model_class,
        allowed_tools=allowed_tools,
        limits=AgentLimits(max_tokens=max_tokens, max_calls=max_calls, max_repairs=1),
        rubric=rubric,
        prompt_version=prompt_version,
    )


def brief_of(inputs: Mapping[str, Artifact]) -> CampaignBrief:
    """The brief with the fields that the agent declares. Reading another one raises."""
    return CampaignBrief.part(inputs["brief"].data)


def framed_brief(inputs: Mapping[str, Artifact]) -> str:
    return frame_untrusted(brief_of(inputs).as_prompt_context(), label="campaign brief")


def named(value: str) -> str:
    """A short value of the brief for a sentence of the task, which stands outside of the frame:
    on one line, without hidden characters and without anything that looks like a frame."""
    return " ".join(neutralise_markers(value).split())


def brand_of(inputs: Mapping[str, Artifact]) -> BrandProfile | None:
    return inputs["brand"].as_model(BrandProfile) if "brand" in inputs else None


def framed_brand(inputs: Mapping[str, Artifact]) -> str:
    """The brand profile as framed data plus a blank line, or "" when there is none.

    A stored profile is user data (it may have been edited by hand or produced by
    a model), so it is framed like any other untrusted input.
    """
    brand = brand_of(inputs)
    if brand is None:
        return ""
    return f"Brand profile:\n{frame_untrusted(brand.digest(), label='brand profile')}\n\n"


def brand_rule(inputs: Mapping[str, Artifact]) -> str:
    """What a writer must do with the brand profile, or "" when there is none."""
    brand = brand_of(inputs)
    if brand is None:
        return ""
    rule = " Write in the brand profile's voice, and never use its banned terms."
    if brand.preferred_terms:
        rule += (
            " A preferred term takes the place of another word for the same thing. Use one only "
            "where the sentence needs that meaning; a text without any is fine."
        )
    if brand.disclaimers:
        rule += " Put its required sentences word for word into the texts that it names."
    return rule


def banned_terms(inputs: Mapping[str, Artifact]) -> list[str]:
    brand = brand_of(inputs)
    return list(brand.banned_terms) if brand is not None else []


def may_repeat(inputs: Mapping[str, Artifact]) -> tuple[str, ...]:
    """What every item of a text may have: the brand and the brief ask for it."""
    brand = brand_of(inputs)
    brief = brief_of(inputs) if "brief" in inputs else None
    return repeatable(
        brand,
        brief.product_name if brief else "",
        brief.given(("key_messages",)).get("key_messages", ()) if brief else (),
    )


def fit_documents(
    documents: Sequence[SourceDocument], room: Room
) -> tuple[list[tuple[str, str]], tuple[str, ...]]:
    """For each document the line that names it and what is read of its text, when all of
    them together have ``room`` in a request. With them comes a step note for each text and
    each address that is cut."""
    fitted, notes = [], []
    for document, read in zip(documents, readings(documents, room), strict=True):
        text = read.text
        if len(text) < len(document.content):
            size = f"first {len(text):,} of {len(document.content):,} characters"
            text = f"{text}\n[cut here: the {size}]"
            notes.append(f"read the {size} of the source {document.name!r}")
        if 0 < read.address < len(document.origin):
            size = f"first {read.address:,} of {len(document.origin):,} characters"
            notes.append(f"read the {size} of the address of the source {document.name!r}")
        fitted.append((read.name, text))
    return fitted, tuple(notes)


def shared_sources(inputs: Mapping[str, Artifact], room: Room) -> tuple[str, tuple[str, ...]]:
    """The user's own documents, framed as data, which share ``room``. With it come the step
    notes of :func:`fit_documents`. Empty when there are none."""
    if "sources" not in inputs:
        return "", ()
    documents = inputs["sources"].as_model(SourceBundle).documents
    if not documents:
        return "", ()
    fitted, notes = fit_documents(documents, room)
    body = "\n\n".join(f"[{name}]\n{text}" for name, text in fitted)
    return f"Your source material:\n{frame_untrusted(body, label='user sources')}\n\n", notes


def framed_sources(inputs: Mapping[str, Artifact], limit: int = MAX_SOURCE_CHARS) -> str:
    """The user's own documents, framed as data, or "" when there are none."""
    text = source_text(inputs)
    if not text.strip():
        return ""
    return f"Your source material:\n{frame_untrusted(text[:limit], label='user sources')}\n\n"


def source_notes(inputs: Mapping[str, Artifact], limit: int = MAX_SOURCE_CHARS) -> tuple[str, ...]:
    """A step note when :func:`framed_sources` shows the model only the start."""
    size = len(source_text(inputs))
    if size <= limit:
        return ()
    return (f"read the first {limit:,} of {size:,} characters of your sources",)


def source_text(inputs: Mapping[str, Artifact]) -> str:
    """All of the user's own documents, or "" when there are none."""
    if "sources" not in inputs:
        return ""
    bundle = inputs["sources"].as_model(SourceBundle)
    return "\n\n".join(f"[{d.heading}]\n{d.content}" for d in bundle.documents)


def content_of(artifact: Artifact) -> Any:
    """The payload as its output contract (``None`` for a kind without one)."""
    model = MODELS_BY_KIND.get(artifact.kind)
    return artifact.as_model(model) if model is not None else None


def digest(artifact: Artifact) -> str:
    """A compact text summary of any library artifact (falls back to its JSON keys)."""
    summary = getattr(content_of(artifact), "digest", None)
    return str(summary()) if callable(summary) else ", ".join(sorted(artifact.data))


def rendered(artifact: Artifact) -> str | None:
    """The deliverable in Markdown (``None`` when its contract does not render one)."""
    to_markdown = getattr(content_of(artifact), "to_markdown", None)
    return str(to_markdown()) if callable(to_markdown) else None


#: What a judge is told next to a text that :func:`fit_texts` had to shorten.
CUT_NOTICE = (
    "A text that ends in [cut here ...] goes on; do not count what is missing against it.\n\n"
)


def fit_texts(texts: Mapping[str, str], limit: int) -> tuple[dict[str, str], tuple[str, ...]]:
    """The texts within ``limit`` characters together, and a step note for each shortened one.

    The short ones stay whole and the long ones share what is left, so that a long first
    text never crowds out the last one.
    """
    fitted, notes = _fit(list(texts), list(texts.values()), limit)
    return dict(zip(texts, fitted, strict=True)), notes


def _fit(
    names: Sequence[str], texts: Sequence[str], limit: int
) -> tuple[list[str], tuple[str, ...]]:
    fitted, notes = [], []
    for name, text, share in zip(names, texts, shares([len(t) for t in texts], limit), strict=True):
        if len(text) <= share:
            fitted.append(text)
            continue
        size = f"first {share:,} of {len(text):,} characters"
        fitted.append(f"{text[:share]}\n[cut here: the {size}]")
        notes.append(f"read the {size} of the {name}")
    return fitted, tuple(notes)


def context(inputs: Mapping[str, Artifact], *names: str) -> str:
    """Framed digests of the named upstream artifacts that are present."""
    blocks = [
        f"{name.replace('_', ' ').title()}:\n{frame_untrusted(digest(inputs[name]), label=name)}"
        for name in names
        if name in inputs
    ]
    return "\n\n".join(blocks)


def feedback_section(inputs: Mapping[str, Artifact]) -> str:
    """The version under revision and its review, both framed as data, and the instruction."""
    if REVIEW_FEEDBACK_INPUT not in inputs:
        return ""
    review = inputs[REVIEW_FEEDBACK_INPUT].as_model(ReviewResult)
    body = (
        f"Score: {review.score:.2f}\nSummary: {review.summary}\n"
        + "".join(f"- Issue: {issue}\n" for issue in review.issues)
        + (f"Instructions: {review.instructions}" if review.instructions else "")
    )
    draft = ""
    instruction = "Write an improved version that fixes these issues."
    if PREVIOUS_DRAFT_INPUT in inputs:
        previous = inputs[PREVIOUS_DRAFT_INPUT]
        text = rendered(previous) or digest(previous)
        fitted, _ = fit_texts({"draft": text}, MAX_DRAFT_CHARS)
        draft = f"\n\nYour previous version:\n{frame_untrusted(fitted['draft'], label='draft')}"
        instruction = "Improve that version: fix these issues and keep what already works."
    return (
        f"{draft}\n\nA reviewer assessed your previous version:\n"
        f"{frame_untrusted(body, label='reviewer feedback')}\n{instruction}"
    )


def risk_notes(kind: str, data: Any, language: str | None = None) -> tuple[str, ...]:
    """A step note naming the phrases in a content deliverable that need proof, or saying that
    no word rules exist for its language (no model call)."""
    if kind not in CONTENT_KINDS:
        return ()
    text = content_text(data)
    if unchecked := why_unchecked(checked_as(text, language)):
        return (f"{unchecked} Read the claims in this text yourself before you publish it.",)
    phrases = sorted({flag.quote.casefold() for flag in rule_flags(kind, text, language)})
    if not phrases:
        return ()
    return (f"check before publishing: {', '.join(map(repr, phrases))} may need proof",)


def agent_output(
    spec: AgentSpec,
    value: BaseModel,
    responses: Sequence[CompletionResponse],
    *,
    notes: Sequence[str] = (),
    claims: tuple[Claim, ...] = (),
    evidence: tuple[Evidence, ...] = (),
    language: str | None = None,
) -> AgentOutput:
    """``value`` as the agent's artifact, with the model calls behind it as provenance."""
    last = responses[-1] if responses else None
    usage = TokenUsage()
    for response in responses:
        usage = usage + response.usage
    artifact = Artifact.from_model(
        spec.output_kind,
        value,
        produced_by=ProducedBy(
            agent_id=spec.id,
            agent_version=spec.version,
            prompt_version=spec.prompt_version,
            provider=last.provider if last else None,
            model=last.model if last else None,
            fallback_from=next((r.fallback_from for r in responses if r.fallback_from), None),
        ),
        claims=claims,
        usage=usage,
        evidence=evidence,
        language=language,
    )
    return AgentOutput(artifact=artifact, notes=tuple(notes))


class StructuredAgent(ABC):
    """An agent that returns one validated JSON payload."""

    spec: ClassVar[AgentSpec]
    output_model: ClassVar[type[BaseModel]]
    #: Who the agent is, as one or two sentences of system prompt.
    role: ClassVar[str]
    #: The JSON shape the model must return (a compact example).
    shape: ClassVar[str]

    @abstractmethod
    def task(self, inputs: Mapping[str, Artifact]) -> str:
        """The user prompt: framed context plus the task."""

    def rules(self, brief: CampaignBrief) -> str:
        """What the optional fields of the brief ask for, after the task ("" without them)."""
        team: list[str] = []
        if self.spec.output_kind in CONTENT_KINDS:
            team = [name for name in FOR_THE_TEAM if f'"{name}"' in self.shape]
        return writing_rules(brief, for_the_team=team)

    def contract(self, given: Mapping[str, Any]) -> tuple[type[BaseModel], str]:
        """What the model must return, and the example of it in the prompt. ``given``: the
        optional fields of the brief that are set, for a contract that depends on one."""
        return self.output_model, self.shape

    def request(self, inputs: Mapping[str, Artifact]) -> str:
        """The task with the rules that hold for all of this agent's texts. A changed text and
        options are asked for with the same words, so no rule is lost there (ADR-061)."""
        rule = brand_rule(inputs) if self.spec.output_kind in CONTENT_KINDS else ""
        brief = brief_of(inputs) if "brief" in inputs else None
        if brief is not None and brief.given():
            rule += self.rules(brief)
        return f"{self.task(inputs)}{rule}"

    def notes(self, value: Any) -> tuple[str, ...]:
        """Concise, user-facing status notes about the result (never private reasoning)."""
        return ()

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        return self.produce(inputs, ctx)

    def produce(
        self,
        inputs: Mapping[str, Artifact],
        ctx: RunContext,
        *,
        extra: str = "",
        evidence: Sequence[Evidence] = (),
        validation_context: dict[str, Any] | None = None,
        notes: Sequence[str] = (),
    ) -> AgentOutput:
        """One structured call, then an artifact that embeds only the evidence it cites.

        With a brand, a writer is told to follow it, and a banned term is a contract
        violation, so the repair loop asks for a rewrite.

        When a person asked for a change (ADR-061), the draft and the instruction take the
        place of the feedback. For one part of the text the model returns only that part.
        """
        spec = self.spec
        if spec.output_kind in CONTENT_KINDS and brand_rule(inputs):
            validation_context = {
                **(validation_context or {}),
                BANNED_TERMS: banned_terms(inputs),
            }
        given = brief_of(inputs).given() if "brief" in inputs else {}
        if given:
            validation_context = {**(validation_context or {}), **given}
        answer_model, shape = self.contract(given)
        ending = feedback_section(inputs)
        metadata: dict[str, str] = {}
        allowed = may_repeat(inputs)
        change = change_request(inputs, spec.output_kind, banned_terms(inputs), allowed)
        edit = change.edit if change else None
        # A change leaves the rest as it is, also items that said the same before.
        if not (change and repeats_in(inputs[PREVIOUS_DRAFT_INPUT].data, allowed)):
            validation_context = {**(validation_context or {}), MAY_REPEAT: allowed}
        if change:
            ending, metadata = change.ending, {"task": TASK}
            version = f"{spec.prompt_version}+{PROMPT_VERSION}"
            spec = spec.model_copy(update={"prompt_version": version})
        if edit:
            shape, answer_model = part_shape(edit), PartAnswer
            validation_context = {PART_EDIT: edit}
        system = with_untrusted_policy(f"{self.role} {JSON_ONLY}")
        user = (
            f"{self.request(inputs)}{extra}{ending}\n\n"
            f"Return ONLY a JSON object of this shape:\n{shape}"
        )
        result = ctx.complete_structured(
            spec,
            CompletionRequest.from_prompts(system, user, metadata=metadata),
            answer_model,
            validation_context=validation_context,
        )
        value = result.value
        if edit and isinstance(value, PartAnswer):
            value = edit.put(value.item)
        claims_fn = getattr(value, "claims", None)
        claims: tuple[Claim, ...] = claims_fn() if callable(claims_fn) else ()
        cited = {eid for claim in claims for eid in claim.evidence_ids}
        all_notes = [*notes, *self.notes(value)]
        repeats = repeats_in(value.model_dump(mode="json"), allowed)
        all_notes.extend(repeat.message for repeat in repeats)
        if (left_out := getattr(value, "left_out", [])) and not edit:
            all_notes.append(f"{len(left_out)} left out: still against a rule after the repair")
        language = given.get("language") if spec.output_kind in _IN_LANGUAGE else None
        if change and (edit or not language):  # one new email does not translate the others
            language = inputs[PREVIOUS_DRAFT_INPUT].language
        all_notes.extend(risk_notes(spec.output_kind, value.model_dump(mode="json"), language))
        if result.repairs:
            all_notes.append(f"output repaired {result.repairs} time(s) to meet the contract")
        output = agent_output(
            spec,
            value,
            result.responses,
            notes=all_notes,
            claims=claims,
            evidence=tuple(e for e in evidence if e.id in cited),
            language=language,
        )
        return output.model_copy(update={"complete": not left_out})
