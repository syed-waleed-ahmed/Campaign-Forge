"""Run exports, reasoning stripping, and the app's view models and session.

None of these tests need Streamlit: the app's logic lives in plain modules.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from campaign_forge.config import Settings
from campaign_forge.core.budget import BudgetLimits
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import CampaignForgeError, WorkflowValidationError
from campaign_forge.exports import (
    SIMULATED_NOTICE,
    artifact_markdown,
    is_simulated,
    markdown_to_html,
    run_html,
    run_json,
    run_markdown,
)
from campaign_forge.orchestration import (
    InMemoryRunStore,
    RunStatus,
    StepDefinition,
    WorkflowEngine,
    default_registry,
    get_template,
)
from campaign_forge.parsing import strip_reasoning
from campaign_forge.providers import FakeProvider, ProviderRouter
from campaign_forge.services import customize
from campaign_forge.ui import (
    SAMPLE_BRAND,
    AppSession,
    build_session,
    demo_session,
    local_session,
    views,
)
from campaign_forge.ui.views import EXAMPLE_BRIEF

from .orchestration_helpers import make_agent, make_engine, step, topic, workflow


@pytest.fixture
def demo() -> Any:
    session = demo_session()
    yield session
    session.close()


def _run(session: AppSession, template: str = "full-campaign", **inputs: Any) -> Any:
    run_id = session.start(get_template(template), {"brief": EXAMPLE_BRIEF, **inputs})
    record = session.record(run_id)
    assert record is not None
    return record


# --------------------------------------------------------------------------- #
# Reasoning never surfaces
# --------------------------------------------------------------------------- #
def test_strip_reasoning_removes_inline_chain_of_thought() -> None:
    assert strip_reasoning('<think>plan it\nstep 2</think>\n{"a": 1}') == '{"a": 1}'
    assert strip_reasoning("<THINKING>x</THINKING>Answer <reasoning>y</reasoning>done") == (
        "Answer done"
    )
    assert strip_reasoning("<think>cut off while reasoning") == ""  # nothing usable left
    assert strip_reasoning("no reasoning here") == "no reasoning here"


# --------------------------------------------------------------------------- #
# Exports
# --------------------------------------------------------------------------- #
def test_exports_of_a_simulated_full_campaign(demo: AppSession) -> None:
    record = _run(demo)
    assert record.status is RunStatus.COMPLETED and is_simulated(record)
    markdown = run_markdown(record)
    assert markdown.startswith(f"> {SIMULATED_NOTICE}")
    assert "# Campaign Brief - EcoSip Reusable Bottle" in markdown
    assert f"Run: {record.run_id}" in markdown and "Status: completed" in markdown

    payload = json.loads(run_json(record))
    assert payload["simulated"] is True and payload["run"]["run_id"] == record.run_id
    assert payload["run"]["status"] == "completed"

    page = run_html(record)
    assert page.startswith("<!doctype html>") and '<p class="notice">SIMULATED' in page
    assert "<h1>Campaign Brief - EcoSip Reusable Bottle</h1>" in page
    assert "<script" not in page and "http" not in page.split("<body>")[0]  # no external assets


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


def test_markdown_export_falls_back_for_runs_without_a_report(demo: AppSession) -> None:
    classic = _run(demo, "classic-campaign")
    assert "# Campaign Brief" in run_markdown(classic)  # the v1 final brief
    kit = _run(demo, "brand-kit")
    markdown = run_markdown(kit)
    assert "## Brand" in markdown and "## Brand Check" in markdown
    # A run that made no call itself can still hold results of a simulated one.
    record = kit.model_copy(update={"events": []})
    assert is_simulated(record) and "SIMULATED" in run_html(record)
    real = {
        key: a.model_copy(
            update={"produced_by": a.produced_by.model_copy(update={"provider": "groq"})}
        )
        for key, a in kit.artifacts.items()
    }
    record = record.model_copy(update={"artifacts": real})
    assert not is_simulated(record) and "SIMULATED" not in run_html(record)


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
    by = ProducedBy(agent_id="t")
    brand = Artifact.from_model("brand.profile@1", SAMPLE_BRAND, produced_by=by)
    assert "**Banned terms:** revolutionary" in artifact_markdown(brand)


def test_runs_without_a_report_or_outputs_export_cleanly() -> None:
    engine, _ = make_engine(make_agent("a"))
    bare = engine.start(workflow(step("a", "a")), topic()).record
    assert "_This run produced no outputs._" in run_markdown(bare)
    flow = workflow(step("a", "a"), outputs={"out": "step:a"})
    assert "## Out" in run_markdown(engine.start(flow, topic()).record)


# --------------------------------------------------------------------------- #
# View models
# --------------------------------------------------------------------------- #
def test_dag_dot_shows_inputs_steps_conditions_and_status(demo: AppSession) -> None:
    definition = get_template("full-campaign")
    planned = views.dag_dot(definition)
    assert planned.startswith("digraph workflow {") and planned.rstrip().endswith("}")
    assert '"input:brand" [label="brand (optional)"' in planned
    assert '{ rank=source; "input:brand"; "input:brief"; "input:sources"; }' in planned
    # A plan's steps are all planned, so the status is not written in them.
    assert '"step:email" [label=<<B>email</B><BR/>email_marketing<BR/>(optional)>' in planned
    assert "[planned]" not in planned
    assert f'"input:brief" -> "step:audience" [color="{views.INPUT_EDGE}"' in planned
    assert '"step:copy" -> "step:ads";' in planned
    skipped = views.dag_dot(definition.with_disabled({"visuals"}))
    disabled = views.STATUS_STYLES["disabled"]
    visuals = next(line for line in skipped.splitlines() if line.startswith('  "step:visuals"'))
    assert "[disabled]" in visuals and f'color="{disabled.line}"' in visuals
    assert f'style="{disabled.style}"' in visuals

    record = _run(demo)
    done = views.dag_dot(record.definition, record.steps)
    assert "[succeeded]" in done and "[skipped]" in done  # brand_check skipped without a brand
    succeeded = views.STATUS_STYLES["succeeded"]
    assert f'fillcolor="{succeeded.fill}", color="{succeeded.line}"' in done
    # Step ids are validated, but a definition built without validation still yields a
    # well-formed HTML-like label.
    tricky = workflow(StepDefinition.model_construct(id="a<b>&c", agent="x"))
    assert "<B>a&lt;b&gt;&amp;c</B>" in views.dag_dot(tricky)
    gated = workflow(step("a", "x", when=({"source": "input:topic", "op": "exists"},)))
    assert '[style=dashed, label="if"]' in views.dag_dot(gated)


def test_graph_alt_names_the_steps_and_their_status(demo: AppSession) -> None:
    definition = get_template("full-campaign")
    plan = views.graph_alt(definition.with_disabled({"visuals"}))
    assert plan.startswith(f"Workflow graph of {definition.name}: 11 steps, audience, market,")
    assert "Skipped: visuals." in plan and plan.endswith("The table below lists the same steps.")
    record = _run(demo)
    done = views.graph_alt(record.definition, record.steps)
    assert "10 succeeded, 1 skipped." in done and "Skipped:" not in done


def test_shift_headings_moves_headings_but_not_code_or_tags() -> None:
    text = "# Title\n##Not a heading\n#tag\n```\n# code\n```\n    # indented code\n###### Deep"
    assert views.shift_headings(text, 3).split("\n") == [
        "#### Title",
        "##Not a heading",
        "#tag",
        "```",
        "# code",
        "```",
        "    # indented code",
        "###### Deep",
    ]


def test_a_deliverable_on_the_page_loads_no_images_from_other_sites() -> None:
    text = "See ![pixel](https://tracker.test/p.png)\n```\n![code](x)\n```\n# ![h](y)"
    assert views.shift_headings(text, 1).split("\n") == [
        "See \\![pixel](https://tracker.test/p.png)",
        "```",
        "![code](x)",
        "```",
        "## \\![h](y)",
    ]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        (r"\![already text](https://t.test/p)", r"\![already text](https://t.test/p)"),
        (r"\\![x](https://t.test/p)", r"\\\![x](https://t.test/p)"),
        ("Write `![alt](url)` here", "Write `![alt](url)` here"),
        ("Example:\n\n    ![alt](url)", "Example:\n\n    ![alt](url)"),
        ("Text\n    ![x](https://t.test/p)", "Text\n    \\![x](https://t.test/p)"),
        ("1. a\n   ```\n![x](https://t.test/p)", "1. a\n   ```\n\\![x](https://t.test/p)"),
        ("| a |\n|---|\n| ![x](y) |", "| a |\n|---|\n| \\![x](y) |"),
        (">" * 30 + " ![x](y)", ">" * 30 + " \\![x](y)"),
        ("[" * 30 + "![x](y)", "[" * 30 + "\\![x](y)"),
        ("[![Buy now](https://t.test/b.png)](https://shop.test)", "[Buy now](https://shop.test)"),
        ("a\r![x](y)", "a\n\\![x](y)"),
    ],
)
def test_only_real_images_are_changed(text: str, shown: str) -> None:
    assert views.link_images(text) == shown


def test_the_html_export_links_images_and_keeps_the_target_of_a_linked_one() -> None:
    rendered = markdown_to_html(
        "![a <b>](https://t.test/p?x=1&y=2)\n\n![](https://t.test/q)\n\n"
        "[![Buy now](https://t.test/b.png)](https://shop.test/checkout)"
    )
    assert "<img" not in rendered
    assert '<a href="https://t.test/p?x=1&amp;y=2">a &lt;b&gt;</a>' in rendered
    assert '<a href="https://t.test/q">https://t.test/q</a>' in rendered
    assert '<a href="https://shop.test/checkout">Buy now</a>' in rendered


def test_shift_headings_keeps_nested_fences_closed_only_by_their_own() -> None:
    text = "````md\n```\n# inside the outer fence\n```\n````\n# After"
    assert views.shift_headings(text, 3).split("\n") == [
        "````md",
        "```",
        "# inside the outer fence",
        "```",
        "````",
        "#### After",
    ]


def test_shift_headings_keeps_indentation_and_container_markers() -> None:
    text = "- Campaign\n\n  ## Email\n\n> # Quoted\n- # Listed\n1. ## Numbered\n- #1 tag"
    assert views.shift_headings(text, 3).split("\n") == [
        "- Campaign",
        "",
        "  ##### Email",
        "",
        "> #### Quoted",
        "- #### Listed",
        "1. ##### Numbered",
        "- #1 tag",
    ]


def test_table_rows(demo: AppSession) -> None:
    record = _run(demo, "brand-kit")
    steps = views.step_rows(record)
    assert [r["step"] for r in steps] == ["audience", "brand", "positioning", "copy", "brand_check"]
    assert all(r["status"] == "succeeded" and r["seconds"] is not None for r in steps)
    assert steps[3]["review"] is not None  # the copy step is reviewed
    runs = views.run_rows([record.overview()])
    assert runs[0]["workflow"] == "brand-kit" and runs[0]["calls"] == record.llm_calls
    usage = views.usage_summary(record)
    assert usage["steps finished"] == "5/5" and usage["model calls"] == record.llm_calls

    plan = views.plan_rows(get_template("full-campaign"))
    by_step = {r["step"]: r for r in plan}
    assert by_step["copy"]["reviewed"].startswith("by critic")
    assert by_step["email"]["condition"] == "input:brief.channels contains 'email'"
    assert by_step["brand_check"]["condition"] == "input:brand exists"

    assert views.provenance(record.outputs()["brand"])["provider"] == "fake"
    research = record.resolve("step:audience")  # cites the simulated search's evidence
    assert research is not None
    assert views.claim_rows(research) and views.evidence_rows(research)
    agents = views.agent_rows(demo.engine.registry)
    assert {"brand_strategist", "brand_consistency", "legacy.manager"} <= {a["id"] for a in agents}


def test_customize_skips_optional_steps_and_sets_limits() -> None:
    definition = get_template("full-campaign")
    limits = definition.limits.model_copy(update={"max_llm_calls": 12})
    custom = customize(definition, skip=["visuals", "social"], limits=limits)
    assert {s.id for s in custom.steps if not s.enabled} == {"visuals", "social"}
    assert custom.limits.max_llm_calls == 12
    assert customize(definition) == definition
    with pytest.raises(CampaignForgeError, match="Only optional steps"):
        customize(definition, skip=["copy"])
    assert isinstance(BudgetLimits.model_validate(custom.limits), BudgetLimits)


def test_studios_map_onto_real_templates() -> None:
    assert len(views.STUDIOS) == 7
    for studio in views.STUDIOS:
        assert views.template_ids(studio) == list(studio.templates)
    assert "full-campaign" in views.template_ids()


def test_input_parsers() -> None:
    raw = EXAMPLE_BRIEF.model_dump_json()
    assert views.parse_brief_json(raw) == EXAMPLE_BRIEF
    assert views.parse_brief_json(f"[{raw}]") == EXAMPLE_BRIEF
    with pytest.raises(CampaignForgeError, match="exactly one"):
        views.parse_brief_json(f"[{raw}, {raw}]")
    with pytest.raises(CampaignForgeError, match="Not valid JSON"):
        views.parse_brief_json(b"{nope")
    with pytest.raises(ValidationError) as caught:
        views.parse_brief_json('{"product_name": "X"}')
    assert any(e.startswith("product_description:") for e in views.errors_of(caught.value))

    assert views.parse_brand_json(SAMPLE_BRAND.model_dump_json()) == SAMPLE_BRAND
    with pytest.raises(CampaignForgeError, match="Not valid JSON"):
        views.parse_brand_json("nope")

    assert views.split_terms("a, b\n c,,") == ["a", "b", "c"]


def test_health_rows_never_show_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "gsk_" + "S" * 30
    settings = Settings(_env_file=None, groq_api_key=secret, research_tools="")  # type: ignore[call-arg]
    rows = views.health_rows(settings, ProviderRouter(settings), mode="local")
    text = json.dumps(rows)
    assert secret not in text
    values = {r["setting"]: r["value"] for r in rows}
    assert values["GROQ_API_KEY"] == "set" and values["OPENAI_API_KEY"] == "not set"
    assert values["Model (strong)"] == "groq / openai/gpt-oss-120b"
    assert values["Research tools"] == "none" and values["Run store"].startswith("JSON")
    sqlite = settings.model_copy(update={"run_store": "sqlite"})
    assert "SQLite" in json.dumps(views.health_rows(sqlite, ProviderRouter(sqlite), mode="local"))

    paid = Settings(_env_file=None, provider="openai")  # type: ignore[call-arg]
    demo_rows = views.health_rows(paid, ProviderRouter(paid), mode="demo")  # FREE_ONLY refuses
    assert any(r["value"].startswith("not available") for r in demo_rows)
    assert any("nothing on the server" in r["value"] for r in demo_rows)


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
def test_demo_session_is_simulated_in_memory_and_seeded(demo: AppSession) -> None:
    assert demo.simulated and not demo.background
    assert [b.name for b in demo.memory.list_brands(demo.scope)] == ["EcoSip"]
    record = _run(demo, "full-campaign", brand=SAMPLE_BRAND)
    assert record.steps["brand_check"].status.value == "succeeded"
    assert demo.runs().runs[0].run_id == record.run_id
    history = demo.memory.list_documents(demo.scope, kind="campaign")
    assert [d.ref for d in history] == [record.run_id]  # completed runs are remembered
    assert demo.record("run-unknown") is None and not demo.is_running(record.run_id)
    with pytest.raises(WorkflowValidationError):
        demo.start(get_template("full-campaign"), {})  # nothing created on invalid input
    assert demo.runs().total == 1


def test_the_demo_stays_simulated_whatever_the_deployment_routes_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CF_AGENT_OVERRIDES", '{"copywriter": {"provider": "groq"}}')
    session = demo_session()
    try:
        assert session.engine.router.resolve("copywriter").provider == "fake"
    finally:
        session.close()


def test_build_session_picks_the_mode(tmp_path: Path) -> None:
    demo = build_session(Settings(_env_file=None))  # type: ignore[call-arg]
    assert demo.mode == "demo"
    demo.close()
    fake = build_session(Settings(_env_file=None, provider="fake", ui_mode="local"))  # type: ignore[call-arg]
    assert fake.mode == "demo"  # CF_PROVIDER=fake is always simulated
    fake.close()
    local = build_session(
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            ui_mode="local",
            groq_api_key="gsk_" + "k" * 30,
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
        )
    )
    assert local.mode == "local" and local.background
    local.close()


def test_local_session_closes_its_memory_when_the_engine_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(settings: Settings) -> WorkflowEngine:
        raise CampaignForgeError("no engine")

    monkeypatch.setattr("campaign_forge.ui.session.build_engine", broken)
    settings = Settings(_env_file=None, ui_mode="local", memory_db=tmp_path / "m.db")  # type: ignore[call-arg]
    with pytest.raises(CampaignForgeError, match="no engine"):
        local_session(settings)  # the autouse leak check proves the memory was closed


def _background_session(
    engine: WorkflowEngine, tmp_path: Path, *, mode: str = "local", history: bool = True
) -> AppSession:
    from campaign_forge.memory import SqliteMemoryStore

    settings = Settings(_env_file=None, provider="fake", memory_history=history)  # type: ignore[call-arg]
    return AppSession(
        mode=mode,  # type: ignore[arg-type]
        settings=settings,
        engine=engine,
        memory=SqliteMemoryStore(tmp_path / "m.db"),
    )


def _wait(session: AppSession, run_id: str) -> None:
    assert session.service.wait(30)
    assert not session.is_running(run_id)


def test_background_runs_report_progress_and_errors(tmp_path: Path) -> None:
    router = ProviderRouter(
        Settings(_env_file=None, provider="fake"),  # type: ignore[call-arg]
        providers={"fake": FakeProvider(offline_responder)},
    )
    engine = WorkflowEngine(default_registry(), router, store=InMemoryRunStore())
    session = _background_session(engine, tmp_path)
    try:
        run_id = session.start(get_template("brand-kit"), {"brief": EXAMPLE_BRIEF})
        _wait(session, run_id)
        record = session.record(run_id)
        assert record is not None and record.status is RunStatus.COMPLETED
        assert session.error(run_id) is None
        assert session.memory.list_documents(session.scope)  # remembered from the thread

        gate = threading.Event()

        def stuck(*args: Any, **kwargs: Any) -> Any:
            gate.wait(5)
            raise CampaignForgeError("provider exploded")

        engine.start = stuck  # type: ignore[method-assign]
        failing = session.start(get_template("brand-kit"), {"brief": EXAMPLE_BRIEF})
        assert session.is_running(failing)
        gate.set()
        _wait(session, failing)
        assert session.error(failing) == "provider exploded" and session.record(failing) is None

        def crash(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("bug")

        engine.start = crash  # type: ignore[method-assign]
        crashed = session.start(get_template("brand-kit"), {"brief": EXAMPLE_BRIEF})
        _wait(session, crashed)
        assert session.error(crashed) == "Unexpected RuntimeError: bug"
    finally:
        session.close()


def test_session_actions_approve_reject_cancel_and_resume(tmp_path: Path) -> None:
    from campaign_forge.exceptions import RateLimitedError

    engine, _ = make_engine(make_agent("a"), make_agent("b"))
    session = _background_session(engine, tmp_path, mode="demo")  # actions run synchronously
    try:
        gated = workflow(step("a", "a"), step("b", "b", after=("a",), approval=True))
        run_id = session.start(gated, topic())
        record = session.record(run_id)
        assert record is not None and record.status is RunStatus.WAITING_FOR_APPROVAL
        session.approve(run_id, "b", approved=True, comment="fine")
        approved = session.record(run_id)
        assert approved is not None and approved.status is RunStatus.COMPLETED

        rejected_id = session.start(gated, topic())
        session.approve(rejected_id, "b", approved=False)
        rejected = session.record(rejected_id)
        assert rejected is not None and rejected.status is RunStatus.CANCELLED

        waiting_id = session.start(gated, topic())
        assert session.cancel(waiting_id).status is RunStatus.CANCELLED
    finally:
        session.close()

    flaky = FakeProvider("ok", failures=[RateLimitedError("slow", retry_after=1.0)])
    engine, _ = make_engine(make_agent("a"), provider=flaky)
    session = _background_session(engine, tmp_path / "second", mode="demo", history=False)
    try:
        run_id = session.start(workflow(step("a", "a")), topic())
        paused = session.record(run_id)
        assert paused is not None and paused.status is RunStatus.PAUSED
        session.resume(run_id)
        resumed = session.record(run_id)
        assert resumed is not None and resumed.status is RunStatus.COMPLETED
        assert session.memory.list_documents(session.scope) == []  # history turned off
    finally:
        session.close()
