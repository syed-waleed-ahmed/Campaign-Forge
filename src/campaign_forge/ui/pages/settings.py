"""Settings and Health, with the switch between demo and live mode."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from ...exceptions import CampaignForgeError
from ..session import AppSession
from ..views import health_rows
from .common import (
    DEMO_SESSION_KEY,
    SELECTED_RUN,
    SESSION_KEY,
    current_session,
    deployment,
    live_label,
)


def render_settings() -> None:
    session = current_session()
    st.title("Settings and Health")
    st.write(
        "Configuration comes from environment variables (see `.env.example`). Keys are shown "
        "only as set or not set."
    )
    st.dataframe(
        health_rows(session.settings, session.engine.router, mode=session.mode), hide_index=True
    )
    if st.button("Check the provider", key="settings-health"):
        router = session.engine.router
        try:
            status = router.provider(router.global_provider).health_check()
        except CampaignForgeError as exc:
            st.error(str(exc))
        else:
            if status.ok:
                st.success(f"{status.provider}: OK ({status.latency_s:.2f} s). {status.detail}")
            else:
                st.error(f"{status.provider}: not OK. {status.detail}")
    _render_live_mode(session)
    st.caption(
        "Set CF_UI_MODE=local to use your configured provider and the CLI's stores; the "
        "default is demo mode."
    )


def _render_live_mode(session: AppSession) -> None:
    """Switch between demo and live mode (the public app only)."""
    public = deployment()
    if session.mode == "local" or not (
        public.owner_key_offered or public.visitor_keys_offered or session.mode == "live"
    ):
        return
    st.subheader("Live mode")
    limits = public.quota.limits
    if session.mode == "live":
        left = session.runs_left()
        st.success(
            f"Live on {live_label(session)}. Each run is capped at {limits.describe()}."
            + ("" if left is None else f" Live runs left: {left}.")
        )
        label = "Back to demo mode" if session.owner_key else "Forget my key"
        if st.button(label, key="live-off"):
            _go_demo()
            st.rerun()
        return
    st.write(
        "Live mode calls Groq's free tier, so outputs come from a real model instead of the "
        f"simulated responder. Each run is capped at {limits.describe()}, and runs and outputs "
        "stay in this browser session only."
    )
    st.warning(
        "What you submit in live mode is sent to Groq and handled under Groq's terms. Do not "
        "enter confidential information."
    )
    if public.owner_key_offered:
        left_today = public.quota.owner_runs_left_today()
        st.caption(
            f"The demo's key: {limits.session_runs} runs per visit, {left_today} of "
            f"{limits.daily_runs} left today for everyone."
        )
        if st.button("Go live on the demo's key", key="live-owner", disabled=left_today == 0):
            _start_live(public.owner_session)
    if public.visitor_keys_offered:
        with st.form("live-visitor", clear_on_submit=True):
            raw = st.text_input(
                "Your Groq API key",
                type="password",
                help="Free at console.groq.com. Held in this browser session's memory only: "
                "never shown, logged or saved, and gone when you close the tab or choose "
                "'Forget my key'.",
            )
            submitted = st.form_submit_button("Go live with my key")
        if submitted:
            _start_live(lambda: public.visitor_session(raw))


def _start_live(build: Callable[[], AppSession]) -> None:
    try:
        session = build()
    except CampaignForgeError as exc:
        st.error(str(exc))
        return
    _go_live(session)
    st.rerun()


def _go_live(session: AppSession) -> None:
    """Make ``session`` (live) current, keeping the demo session to come back to."""
    current = current_session()
    if current.simulated:
        st.session_state[DEMO_SESSION_KEY] = current
    else:
        _retire(current)
    st.session_state[SESSION_KEY] = session
    st.session_state.pop(SELECTED_RUN, None)


def _go_demo() -> None:
    """Back to the demo session. A live session's key goes with it."""
    current = current_session()
    demo = st.session_state.pop(DEMO_SESSION_KEY, None)
    if not isinstance(demo, AppSession):
        demo = deployment().first_session()
    st.session_state[SESSION_KEY] = demo
    st.session_state.pop(SELECTED_RUN, None)
    _retire(current)


def _retire(session: AppSession) -> None:
    """Release a session we leave. A run still executing finishes, then is dropped."""
    if session.mode == "live" and not session.service.active_count():
        session.close()
