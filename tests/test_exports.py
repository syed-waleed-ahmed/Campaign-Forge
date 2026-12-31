"""What an export shows of a text: Markdown of every artifact, HTML that loads and runs nothing."""

from __future__ import annotations

from typing import Any

from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.exports import artifact_markdown, is_simulated, markdown_to_html
from campaign_forge.orchestration import RunStatus, get_template
from campaign_forge.orchestration.factory import simulated_engine

from .agent_helpers import EXAMPLE_BRIEF


def test_html_export_never_passes_raw_html_or_script_links() -> None:
    hostile = "# T\n\n<script>alert(1)</script>\n\n[x](javascript:alert(1)) <b>bold</b>"
    rendered = markdown_to_html(hostile)
    assert "<script>" not in rendered and "&lt;script&gt;" in rendered
    assert 'href="javascript' not in rendered and "<b>" not in rendered
    assert "<table>" in markdown_to_html("| a | b |\n| - | - |\n| 1 | 2 |")


def test_html_export_loads_nothing_from_other_sites() -> None:
    rendered = markdown_to_html("![pixel](https://tracker.test/p.png) and [a link](https://x.test)")
    assert "<img" not in rendered and "pixel" in rendered
    assert '<a href="https://x.test">a link</a>' in rendered


def test_the_html_export_links_images_and_keeps_the_target_of_a_linked_one() -> None:
    rendered = markdown_to_html(
        "![a <b>](https://t.test/p?x=1&y=2)\n\n![](https://t.test/q)\n\n"
        "[![Buy now](https://t.test/b.png)](https://shop.test/checkout)"
    )
    assert "<img" not in rendered
    assert '<a href="https://t.test/p?x=1&amp;y=2">a &lt;b&gt;</a>' in rendered
    assert '<a href="https://t.test/q">https://t.test/q</a>' in rendered
    assert '<a href="https://shop.test/checkout">Buy now</a>' in rendered


def test_artifact_markdown_handles_every_shape() -> None:
    report = Artifact(
        kind="report.campaign_brief@1",
        data={"title": "T", "markdown": "# Report body", "missing_inputs": [], "assumptions": []},
        produced_by=ProducedBy(agent_id="t"),
    )
    assert artifact_markdown(report) == "# Report body"  # the report itself, not its digest
    plan = Artifact(
        kind="research.plan@1", data={"queries": ["q"]}, produced_by=ProducedBy(agent_id="t")
    )
    assert artifact_markdown(plan) == "- q"

    def art(data: dict[str, Any], kind: str = "custom.thing@1") -> Artifact:
        return Artifact(kind=kind, data=data, produced_by=ProducedBy(agent_id="t"))

    assert artifact_markdown(art({"text": "hello"})) == "hello"
    assert artifact_markdown(art({"markdown": "# Hi"})) == "# Hi"
    assert artifact_markdown(art({"prompts": ["a", "b"]})) == "- a\n- b"
    assert artifact_markdown(art({"a": 1, "b": 2})).startswith("```json")
    profile = BrandProfile(name="EcoSip", voice="Plain and warm", banned_terms=["revolutionary"])
    brand = Artifact.from_model("brand.profile@1", profile, produced_by=ProducedBy(agent_id="t"))
    assert "**Banned terms:** revolutionary" in artifact_markdown(brand)


def test_a_run_is_simulated_by_its_calls_or_by_its_results() -> None:
    record = simulated_engine().start(get_template("brand-kit"), {"brief": EXAMPLE_BRIEF}).record
    assert record.status is RunStatus.COMPLETED and is_simulated(record)
    # A run that made no call itself can still hold results of a simulated one.
    reused = record.model_copy(update={"events": []})
    assert is_simulated(reused)
    real = {
        key: a.model_copy(
            update={"produced_by": a.produced_by.model_copy(update={"provider": "groq"})}
        )
        for key, a in record.artifacts.items()
    }
    assert not is_simulated(reused.model_copy(update={"artifacts": real}))
