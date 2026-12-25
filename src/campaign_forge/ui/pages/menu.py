"""The navigation menu and the sidebar."""

from __future__ import annotations

from typing import Any

import streamlit as st

from ... import __version__
from .common import VIEWS, current_session, live_label


def navigation() -> Any:
    """The 16 navigation entries of ADR-018 (9 views and 7 studios)."""

    def page(name: str, title: str, icon: str, *, default: bool = False) -> Any:
        return st.Page(
            f"{VIEWS}/{name}.py", title=title, icon=f":material/{icon}:", default=default
        )

    return st.navigation(
        {
            "Workspace": [
                page("dashboard", "Dashboard", "dashboard", default=True),
                page("new_run", "New Run", "play_circle"),
                page("inspector", "Run Inspector", "monitoring"),
                page("history", "History", "history"),
            ],
            "Studios": [
                page("studio_research", "Research Studio", "travel_explore"),
                page("studio_strategy", "Strategy Studio", "strategy"),
                page("studio_content", "Content Studio", "edit_note"),
                page("studio_seo", "SEO Studio", "trending_up"),
                page("studio_creative", "Creative Studio", "palette"),
                page("studio_social", "Social Studio", "forum"),
                page("studio_analytics", "Analytics Studio", "query_stats"),
            ],
            "Library": [
                page("brand_memory", "Brand Memory", "sell"),
                page("agents", "Agents", "smart_toy"),
                page("workflow_builder", "Workflow Builder", "account_tree"),
                page("evaluation_lab", "Evaluation Lab", "science"),
            ],
            "System": [page("settings", "Settings and Health", "settings")],
        }
    )


def render_sidebar() -> None:
    session = current_session()
    with st.sidebar:
        if session.simulated:
            st.warning(
                "**Demo mode.** Agents are answered by a simulated responder, and nothing you "
                "enter is stored on the server."
            )
        elif session.mode == "live":
            left = session.runs_left()
            note = "" if left is None else f" Live runs left: {left}."
            st.success(f"**Live mode** on {live_label(session)} (Groq).{note}")
        else:
            st.info(f"**Local mode.** Provider: {session.engine.router.global_provider}.")
        st.caption(f"Campaign Forge {__version__}")
