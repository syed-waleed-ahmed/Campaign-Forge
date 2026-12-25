"""Workflow Builder: adapt a template or upload a definition."""

from __future__ import annotations

import streamlit as st

from ...exceptions import ConfigurationError, WorkflowValidationError
from ...loaders import json_text
from ...orchestration.definition import WorkflowDefinition, load_definition
from ...orchestration.templates import BUILTIN_TEMPLATES, get_template
from ..views import template_label
from .common import CUSTOM_DEFINITION, VIEWS, choose, current_session, proof
from .new_run import plan_controls


def render_workflow_builder() -> None:
    session = current_session()
    st.title("Workflow Builder")
    st.write(
        "Start from a template, skip optional steps and set the budget; or upload a JSON "
        "definition. Every definition is validated against the agent registry."
    )
    template_tab, upload_tab = st.tabs(["From a template", "Upload JSON"])
    definition: WorkflowDefinition | None = None
    with template_tab:
        template = choose(
            "Template",
            list(BUILTIN_TEMPLATES),
            format_func=template_label,
            key="builder-template",
        )
        definition = plan_controls(get_template(template or "full-campaign"), "builder")
    with upload_tab:
        uploaded = st.file_uploader("Workflow definition (JSON)", type=["json"], key="builder-file")
        if uploaded is not None:
            try:
                definition = load_definition(json_text(uploaded.getvalue(), uploaded.name))
                st.caption(f"Using the uploaded definition: {uploaded.name}")
            except WorkflowValidationError as exc:
                st.error("Invalid definition:\n\n" + "\n".join(f"- {p}" for p in exc.problems))
                return
            except ConfigurationError as exc:
                st.error(str(exc))
                return
    try:
        session.engine.validate(definition)
    except WorkflowValidationError as exc:
        st.error("Not valid:\n\n" + "\n".join(f"- {p}" for p in exc.problems))
        return
    st.success(f"Valid: {definition.id}@{definition.version}, {len(definition.steps)} steps.")
    proof(definition)
    payload = definition.model_dump_json(indent=2)
    cols = st.columns(4)
    cols[0].download_button(
        "Download JSON", payload, f"{definition.id}.json", "application/json", key="builder-dl"
    )
    if cols[1].button("Use in New Run", type="primary", key="builder-use"):
        st.session_state[CUSTOM_DEFINITION] = payload
        st.switch_page(f"{VIEWS}/new_run.py")
    with st.expander("Definition (JSON)"):
        st.code(payload, language="json")
