"""What the pages share: the session, the keys of its state and small widgets."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import streamlit as st

from ...config import Settings
from ...logging_config import configure_logging
from ...orchestration.definition import WorkflowDefinition
from ...orchestration.state import StepState
from ..session import AppSession, Deployment
from ..views import PLAN_LEGEND, RUN_LEGEND, dag_dot, graph_alt, plan_rows

SESSION_KEY = "campaign_forge_session"
#: The demo session, kept while the visitor tries live mode.
DEMO_SESSION_KEY = "campaign_forge_demo_session"
SELECTED_RUN = "campaign_forge_selected_run"
CUSTOM_DEFINITION = "campaign_forge_custom_definition"
#: The folder of the page scripts, relative to the app's main file.
VIEWS = "views"
_STATUS_COLOR = {
    "completed": "green",
    "succeeded": "green",
    "running": "blue",
    "planning": "blue",
    "pending": "gray",
    "skipped": "gray",
    "paused": "orange",
    "waiting_for_approval": "orange",
    "failed": "red",
    "cancelled": "red",
}


@st.cache_resource(show_spinner=False)
def deployment() -> Deployment:
    """Shared by every browser session of this process: settings and live-mode caps.

    Streamlit loads ``.streamlit/secrets.toml`` (Streamlit Community Cloud's
    secrets) into the environment at startup, so ``Settings()`` sees the owner's
    key there. Logging is configured once, with every configured secret redacted.
    """
    settings = Settings()
    configure_logging(
        settings.log_level,
        secrets=settings.secret_values(),
        log_format=settings.log_format,
    )
    return Deployment.from_settings(settings)


def current_session() -> AppSession:
    """This browser session's state, created on first use (demo mode by default)."""
    session = st.session_state.get(SESSION_KEY)
    if not isinstance(session, AppSession):
        session = deployment().first_session()
        st.session_state[SESSION_KEY] = session
    return session


def live_label(session: AppSession) -> str:
    return "the demo's key" if session.owner_key else "your own Groq key"


def choose(label: str, options: Sequence[str], **kwargs: Any) -> str | None:
    """A select box over strings. ``None`` means nothing is selected (no options)."""
    value = st.selectbox(label, list(options), **kwargs)
    return value if isinstance(value, str) else None


def status_text(value: str) -> str:
    color = _STATUS_COLOR.get(value, "gray")
    return f":{color}[{value.replace('_', ' ')}]"


def open_run(run_id: str) -> None:
    st.session_state[SELECTED_RUN] = run_id
    st.switch_page(f"{VIEWS}/inspector.py")


def table(rows: Sequence[Mapping[str, Any]], *, max_rows: int = 16) -> None:
    """A data grid tall enough to show up to ``max_rows`` rows without scrolling inside it."""
    # Streamlit draws 35 px rows; the header is one more row, plus the frame.
    st.dataframe(list(rows), hide_index=True, height=(min(len(rows), max_rows) + 1) * 35 + 3)


def proof(definition: WorkflowDefinition, steps: Mapping[str, StepState] | None = None) -> None:
    """The workflow graph with its legend, then the table that carries the same facts."""
    st.graphviz_chart(dag_dot(definition, steps), alt=graph_alt(definition, steps))
    st.caption(PLAN_LEGEND if steps is None else RUN_LEGEND)
    if steps is None:
        table(plan_rows(definition))


def downloads(files: Sequence[tuple[str, str, str, str, str]]) -> None:
    """Download buttons side by side: (label, data, file name, MIME type, key)."""
    for column, (label, data, name, mime, key) in zip(
        st.columns(len(files) + 2), files, strict=False
    ):
        column.download_button(label, data, name, mime, key=key)
