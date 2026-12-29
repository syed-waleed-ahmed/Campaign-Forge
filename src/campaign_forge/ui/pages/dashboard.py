"""Dashboard: the session at a glance and what each workflow delivers."""

from __future__ import annotations

import streamlit as st

from ...orchestration.state import RunStatus
from ...orchestration.templates import BUILTIN_TEMPLATES
from ..views import run_rows, unreadable_notice
from .common import VIEWS, current_session, deployment, live_label, table


def render_dashboard() -> None:
    session = current_session()
    st.title("Campaign Forge")
    st.write(
        "Turn a product brief into a reviewed marketing campaign: research, strategy, copy, "
        "channel content and a final campaign brief. You approve the plan before anything "
        "runs, every claim is labeled, and every step can be inspected."
    )
    if session.simulated:
        st.info(
            "You are in demo mode: every run is simulated by a deterministic offline responder, "
            "so you can try every workflow without an API key."
        )
        public = deployment()
        if public.owner_key_offered or public.visitor_keys_offered:
            st.page_link(
                f"{VIEWS}/settings.py",
                label="Try live mode (real model calls on Groq's free tier)",
                icon=":material/bolt:",
            )
    elif session.mode == "live":
        st.info(
            f"Live mode on {live_label(session)}: runs call Groq for real, each capped at "
            f"{session.quota.limits.describe() if session.quota else 'the plan budget'}."
        )
    st.page_link(f"{VIEWS}/new_run.py", label="Start a new run", icon=":material/play_circle:")

    st.subheader("This session")
    page = session.runs()
    runs = page.runs
    if notice := unreadable_notice(page):
        st.warning(notice)
    if runs:
        needs_action = (RunStatus.PAUSED, RunStatus.WAITING_FOR_APPROVAL)
        cols = st.columns(4)
        cols[0].metric("Runs", len(runs))
        cols[1].metric("Completed", sum(r.status is RunStatus.COMPLETED for r in runs))
        cols[2].metric("Need action", sum(r.status in needs_action for r in runs))
        cols[3].metric("Tokens used", f"{sum(r.usage.total_tokens for r in runs):,}")
        table(run_rows(runs[:5]))
        st.page_link(f"{VIEWS}/history.py", label="All runs and notes", icon=":material/history:")
    else:
        st.write(
            "No runs yet. New Run opens with an example brief, the EcoSip bottle, already "
            "filled in: check the plan and approve it to see a whole campaign."
        )

    st.subheader("Workflows")
    st.write("Each workflow is a plan of agent steps. This is what each one delivers.")
    st.markdown(
        "\n".join(
            f"- **{t.name}** :gray[{t.id}]  \n  {t.description}" for t in BUILTIN_TEMPLATES.values()
        )
    )
