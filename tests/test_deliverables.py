"""Nothing an agent wrote may be missing from what people, critics and exports read."""

from __future__ import annotations

import itertools
import json
from collections.abc import Iterator
from typing import Annotated, Any, Literal, get_args, get_origin

import pytest
from annotated_types import Ge, MinLen
from pydantic import BaseModel

from campaign_forge.agents.library.common import fit_texts, rendered
from campaign_forge.agents.schemas import (
    ADS_KIND,
    BRIEF_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    MODELS_BY_KIND,
    REPORT_KIND,
    SOURCES_KIND,
    AdPack,
    EmailSequence,
)
from campaign_forge.config import Settings
from campaign_forge.domain.brand import BRAND_KIND, BrandProfile
from campaign_forge.domain.review import REVIEW_SUBJECT_INPUT
from campaign_forge.evaluation.checks import check_artifact
from campaign_forge.evaluation.offline import OfflineSearch, offline_responder
from campaign_forge.exports import artifact_markdown
from campaign_forge.orchestration import InMemoryRunStore, WorkflowEngine
from campaign_forge.orchestration.templates import default_registry, full_campaign
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.tools import ToolBox

from .agent_helpers import BRIEF, artifact, offline_answer, run_context

#: Fields with a rule of their own; "{}" is the unique word the test looks for.
_SPECIAL = {
    "image_prompt": "a wide studio photo of the product called {} on slate",
    "aspect_ratio": "4:5",
    "text": "[{}]",
}
#: Labels that code writes and the Markdown spells out in a sentence.
_LABELS = {"baseline_source"}
#: The user's own input, and the report, whose Markdown is assembled from the other kinds.
_NOT_RENDERED = {BRIEF_KIND, SOURCES_KIND, REPORT_KIND}


class _Filler:
    """Builds a payload in which every field is set and every string is a unique word."""

    def __init__(self) -> None:
        self._numbers = itertools.count(1)
        self._choices: dict[str, Iterator[Any]] = {}

    def model(self, model: type[BaseModel]) -> dict[str, Any]:
        data = {}
        for name, info in model.model_fields.items():
            annotation = Annotated[(info.annotation, *info.metadata)] if info.metadata else None
            data[name] = self.value(annotation or info.annotation, name)
        if "lead_magnets" in data:  # a lead magnet names one of the stages
            for magnet in data["lead_magnets"]:
                magnet["stage"] = data["stages"][0]["name"]
        return data

    def value(self, annotation: Any, name: str) -> Any:
        rules: tuple[Any, ...] = ()
        while get_origin(annotation) is Annotated:
            annotation, *more = get_args(annotation)
            rules = (*rules, *more)
        origin, args = get_origin(annotation), get_args(annotation)
        if origin is Literal:
            return next(self._choices.setdefault(f"{name}{args}", itertools.cycle(args)))
        if origin in (list, tuple):
            least = max([r.min_length for r in rules if isinstance(r, MinLen)] or [0])
            return [self.value(args[0], name) for _ in range(max(least, 2))]
        if origin is dict:
            return {self.value(args[0], name): self.value(args[1], name)}
        if args:  # Optional[...]
            return self.value(args[0], name)
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return self.model(annotation)
        if annotation is bool:
            return False
        if annotation is float:
            return 0.5
        if annotation is int:
            return max([1, *(r.ge for r in rules if isinstance(r, Ge))])
        return _SPECIAL.get(name, "{}").format(f"word{next(self._numbers)}x")


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in _LABELS:
                yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _plain(text: str) -> str:
    return " ".join(text.replace("\\|", "|").replace("_", " ").split()).casefold()


@pytest.mark.parametrize("kind", sorted(set(MODELS_BY_KIND) - _NOT_RENDERED))
def test_every_text_of_a_deliverable_is_in_its_markdown(kind: str) -> None:
    subject = artifact(
        kind, MODELS_BY_KIND[kind].model_validate(_Filler().model(MODELS_BY_KIND[kind]))
    )
    shown = _plain(artifact_markdown(subject))
    missing = [text for text in _strings(subject.data) if _plain(text) not in shown]
    assert not missing
    assert rendered(subject)


def _emails(**changes: Any) -> EmailSequence:
    data = offline_answer("email_marketing")
    for number, email in enumerate(data["emails"], start=1):
        email["body"] = f"Hello,\nthis is letter {number}.\n\nIt has | two paragraphs."
        email.update(changes)
    return EmailSequence.model_validate(data)


def test_an_email_keeps_its_line_breaks() -> None:
    assert "Hello,  \nthis is letter 1.\n\nIt has | two paragraphs." in _emails().to_markdown()


def test_the_critic_reads_the_emails_themselves() -> None:
    ctx, provider = run_context()
    critic = default_registry().create("critic")
    critic.run(
        {
            REVIEW_SUBJECT_INPUT: artifact(EMAIL_KIND, _emails()),
            "brief": artifact(BRIEF_KIND, BRIEF),
        },
        ctx,
    )
    prompt = provider.requests[0].messages[-1].content
    assert all(f"this is letter {n}." in prompt for n in (1, 2, 3))


def test_a_shortened_text_says_so_and_no_deliverable_is_crowded_out() -> None:
    fitted, notes = fit_texts({"copy": "c" * 900, "ads": "short", "email": "e" * 9000}, 2000)
    assert fitted["ads"] == "short" and fitted["copy"] == "c" * 900
    assert fitted["email"].startswith("e" * 1000)
    assert "first 1,095 of 9,000 characters" in fitted["email"]
    assert notes == ("read the first 1,095 of 9,000 characters of the email",)
    assert fit_texts({"copy": "fits"}, 2000) == ({"copy": "fits"}, ())


@pytest.mark.parametrize("agent", ["brand_consistency", "safety_reviewer"])
def test_judges_of_several_deliverables_read_a_part_of_each(agent: str) -> None:
    ctx, provider = run_context()
    copy = offline_answer("copywriter")
    copy["body_copy"] = "long copy " * 390
    ads = AdPack.model_validate(
        {
            "variants": [
                {
                    "platform": "newsletter",
                    "headline": f"h{n}",
                    "primary_text": "long ad " * 480,
                    "call_to_action": "Go",
                }
                for n in range(3)
            ]
        }
    )
    inputs = {
        "copy": artifact(CORE_COPY_KIND, MODELS_BY_KIND[CORE_COPY_KIND].model_validate(copy)),
        "ads": artifact(ADS_KIND, ads),
        "email": artifact(EMAIL_KIND, _emails()),
    }
    if agent == "brand_consistency":
        inputs["brand"] = artifact(BRAND_KIND, BrandProfile(name="EcoSip", voice="Warm."))
    output = default_registry().create(agent).run(inputs, ctx)
    assert "this is letter 1." in provider.requests[0].messages[-1].content
    assert any("characters of the ads" in note for note in output.notes)


def test_risky_phrases_are_named_wherever_content_is_made() -> None:
    risky = artifact(EMAIL_KIND, _emails(subject="Guaranteed and eco-friendly"))
    result = next(r for r in check_artifact(risky) if r.name == "risky_claims")
    assert not result.passed and not result.critical
    assert "'Guaranteed'" in result.detail and "'eco-friendly'" in result.detail
    assert next(
        r for r in check_artifact(artifact(EMAIL_KIND, _emails())) if r.name == "risky_claims"
    ).passed


def test_the_report_lists_risky_phrases_without_a_safety_step() -> None:
    def responder(request: CompletionRequest) -> str:
        if request.metadata["agent"] != "email_marketing":
            return offline_responder(request)
        data = json.loads(offline_responder(request))
        data["emails"][0]["body"] = "This bottle is eco-friendly."
        return json.dumps(data)

    settings = Settings(_env_file=None, provider="fake")  # type: ignore[call-arg]
    engine = WorkflowEngine(
        default_registry(),
        ProviderRouter(settings, providers={"fake": FakeProvider(responder)}),
        store=InMemoryRunStore(),
        tools=ToolBox([OfflineSearch()]),
    )
    result = engine.start(full_campaign(), {"brief": BRIEF})
    report = result.record.outputs()["report"].data["markdown"]
    assert "This bottle is eco-friendly." in report
    section = report.split("## Claims to check before publishing")[1]
    assert "| environmental | Email sequence | eco-friendly |" in section
    assert any("'eco-friendly'" in note for note in result.record.steps["email"].notes)
