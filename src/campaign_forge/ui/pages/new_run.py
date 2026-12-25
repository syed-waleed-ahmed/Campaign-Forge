"""New Run and the studios: fill in the brief, check the plan, approve it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import streamlit as st
from pydantic import ValidationError

from ...core.budget import BudgetLimits
from ...domain.brand import BrandProfile
from ...exceptions import CampaignForgeError, WorkflowValidationError
from ...loaders import json_text
from ...models import CampaignBrief
from ...orchestration.definition import WorkflowDefinition, load_definition
from ...orchestration.templates import get_template
from ...services.plans import customize
from ..session import AppSession
from ..views import (
    EXAMPLE_BRIEF,
    STUDIOS_BY_ID,
    Studio,
    errors_of,
    parse_brief_json,
    template_ids,
    template_label,
    user_sources,
)
from .common import CUSTOM_DEFINITION, choose, current_session, live_label, open_run, proof

_CUSTOM = "custom"
_NO_BRAND = "(no brand)"


def _custom_definition() -> WorkflowDefinition | None:
    raw = st.session_state.get(CUSTOM_DEFINITION)
    if not isinstance(raw, str):
        return None
    try:
        return load_definition(raw)
    except WorkflowValidationError:
        return None


def _brief_input(prefix: str) -> CampaignBrief | None:
    form_tab, upload_tab = st.tabs(["Fill in the brief", "Upload a JSON brief"])
    with upload_tab:
        uploaded = st.file_uploader("Brief (JSON)", type=["json"], key=f"{prefix}-brief-file")
    with form_tab:
        name = st.text_input("Product name", EXAMPLE_BRIEF.product_name, key=f"{prefix}-name")
        description = st.text_area(
            "Product description", EXAMPLE_BRIEF.product_description, key=f"{prefix}-desc"
        )
        audience = st.text_input(
            "Target audience", EXAMPLE_BRIEF.target_audience, key=f"{prefix}-audience"
        )
        left, right = st.columns(2)
        goal = left.text_input("Goal", EXAMPLE_BRIEF.goal, key=f"{prefix}-goal")
        tone = right.text_input("Tone", EXAMPLE_BRIEF.tone, key=f"{prefix}-tone")
        channels = st.text_input(
            "Channels (comma-separated)",
            ", ".join(EXAMPLE_BRIEF.channels),
            key=f"{prefix}-channels",
        )
    try:
        if uploaded is not None:
            st.caption(f"Using the uploaded brief: {uploaded.name}")
            return parse_brief_json(json_text(uploaded.getvalue(), uploaded.name))
        return CampaignBrief(
            product_name=name,
            product_description=description,
            target_audience=audience,
            goal=goal,
            tone=tone,
            channels=channels,
        )
    except ValidationError as exc:
        st.error("The brief is not valid yet:\n\n" + "\n".join(f"- {e}" for e in errors_of(exc)))
    except CampaignForgeError as exc:
        st.error(str(exc))
    return None


def _brand_input(session: AppSession, prefix: str) -> BrandProfile | None:
    brands = session.memory.list_brands(session.scope)
    choice = choose(
        "Brand (optional)",
        [_NO_BRAND, *(b.name for b in brands)],
        key=f"{prefix}-brand",
        help="The copywriter writes in the brand's voice and may not use its banned terms.",
    )
    return next((b for b in brands if b.name == choice), None)


def _sources_input(prefix: str) -> Any:
    notes = st.text_area(
        "Your notes or source material (optional)",
        key=f"{prefix}-notes",
        help="Research agents cite it as user-provided evidence.",
    )
    files = st.file_uploader(
        "Source files (optional)",
        type=["txt", "md", "csv", "json"],
        accept_multiple_files=True,
        key=f"{prefix}-sources",
    )
    sources, messages = user_sources(notes, [(f.name, f.getvalue()) for f in files or []])
    for message in messages:
        st.warning(message)
    return sources


def plan_controls(definition: WorkflowDefinition, prefix: str) -> WorkflowDefinition:
    optional = [s.id for s in definition.steps if s.optional]
    skip = st.multiselect("Skip optional steps", optional, key=f"{prefix}-skip")
    limits = definition.limits
    # The field takes whole seconds; a workflow may set less than one.
    longest = max(int(limits.max_wall_seconds), 1)
    cols = st.columns(3)
    calls = cols[0].number_input(
        "Max model calls", 1, limits.max_llm_calls, limits.max_llm_calls, key=f"{prefix}-calls"
    )
    tokens = cols[1].number_input(
        "Max tokens",
        min(1_000, limits.max_total_tokens),
        limits.max_total_tokens,
        limits.max_total_tokens,
        step=1_000,
        key=f"{prefix}-tokens",
    )
    seconds = cols[2].number_input(
        "Max seconds",
        min(60, longest),
        longest,
        longest,
        step=60,
        key=f"{prefix}-seconds",
    )
    budget = limits.model_copy(
        update={
            "max_llm_calls": int(calls),
            "max_total_tokens": int(tokens),
            "max_wall_seconds": min(float(seconds), limits.max_wall_seconds),
        }
    )
    return customize(definition, skip=skip, limits=BudgetLimits.model_validate(budget))


def render_new_run(studio: Studio | None = None) -> None:
    session = current_session()
    prefix = studio.id if studio else "new"
    st.title(studio.title if studio else "New Run")
    if studio:
        st.write(studio.description)
    else:
        st.write("Fill in the brief, check the plan, then approve it. Nothing runs until you do.")
    options = template_ids(studio)
    custom = None if studio else _custom_definition()
    if custom is not None:
        options = [_CUSTOM, *options]

    def label(template_id: str) -> str:
        if template_id == _CUSTOM and custom is not None:
            return f"Custom: {custom.name} (from the Workflow Builder)"
        return template_label(template_id)

    template = choose("Workflow", options, format_func=label, key=f"{prefix}-template")
    if template is None:
        return
    chosen = custom if template == _CUSTOM and custom is not None else get_template(template)
    definition = session.capped(chosen)
    st.caption(definition.description)

    # A real sequence, so the sections are numbered: brief, context (when the workflow
    # takes any), plan, approval.
    number = iter(range(1, 5))
    st.subheader(f"{next(number)}. Brief")
    brief = _brief_input(prefix)
    inputs: dict[str, Any] = {}
    if definition.input_kind("brand") or definition.input_kind("sources"):
        st.subheader(f"{next(number)}. Context")
    if definition.input_kind("brand"):
        brand = _brand_input(session, prefix)
        if brand is not None:
            inputs["brand"] = brand
    if definition.input_kind("sources"):
        sources = _sources_input(prefix)
        if sources is not None:
            inputs["sources"] = sources

    st.subheader(f"{next(number)}. Plan")
    # Live caps lower the maximums, so live mode has its own widgets.
    plan = plan_controls(definition, f"{prefix}-live" if session.mode == "live" else prefix)
    proof(plan)

    st.subheader(f"{next(number)}. Approve")
    _approval(session, plan, brief, inputs, prefix)


def _cost_note(session: AppSession) -> str:
    """What starting a run means in this mode: who is called and what it uses up."""
    if session.simulated:
        return "Simulated: no provider is called and nothing is stored on the server."
    if session.mode == "live":
        left = session.runs_left()
        return (
            f"Live on {live_label(session)}: real calls to Groq, kept in this browser session "
            "only. Free tiers may pause on rate limits."
            + ("" if left is None else f" Live runs left on the demo's key: {left}.")
        )
    return (
        f"Runs on {session.engine.router.global_provider}; free tiers may pause on rate "
        "limits, and the run resumes from its checkpoint."
    )


def _approval(
    session: AppSession,
    plan: WorkflowDefinition,
    brief: CampaignBrief | None,
    inputs: Mapping[str, Any],
    prefix: str,
) -> None:
    """The plan in one line and the button that starts it. Without a brief it stays off."""
    with st.container(border=True):
        limits = plan.limits
        steps = sum(s.enabled for s in plan.steps)
        st.markdown(
            f"**{plan.name}**: {steps} steps, within {limits.max_llm_calls} model calls, "
            f"{limits.max_total_tokens:,} tokens and {limits.max_wall_seconds / 60:g} minutes."
        )
        st.caption(_cost_note(session))
        if brief is None:
            st.caption("Fix the brief above to approve the plan.")
        approved = st.button(
            "Approve and run", type="primary", disabled=brief is None, key=f"{prefix}-run"
        )
        if approved and brief is not None:
            try:
                run_id = session.start(plan, {"brief": brief, **inputs})
            except WorkflowValidationError as exc:
                st.error("The plan is not valid:\n\n" + "\n".join(f"- {p}" for p in exc.problems))
                return
            except CampaignForgeError as exc:
                st.error(str(exc))
                return
            open_run(run_id)


def render_studio(studio_id: str) -> None:
    render_new_run(STUDIOS_BY_ID[studio_id])
