"""Agents: the registry, one entry per agent."""

from __future__ import annotations

import streamlit as st

from ..views import agent_rows
from .common import current_session, table


def render_agents() -> None:
    session = current_session()
    registry = session.engine.registry
    st.title("Agents")
    table(agent_rows(registry))
    for spec in registry.specs():
        with st.expander(f"{spec.name} ({spec.id})"):
            st.write(spec.description)
            st.json(
                {
                    "inputs": [
                        {"name": i.name, "kind": i.kind, "required": i.required}
                        for i in spec.inputs
                    ],
                    "output": spec.output_kind,
                    "capabilities": list(spec.capabilities),
                    "rubric": list(spec.rubric),
                    "model class": spec.model_class.value,
                    "limits": spec.limits.model_dump(),
                }
            )
