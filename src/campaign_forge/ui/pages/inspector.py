"""Run Inspector: the progress, the deliverables and the actions of one run."""

from __future__ import annotations

import json
import zlib
from collections.abc import Callable
from functools import partial

import streamlit as st

from ...domain.brand import BRAND_KIND, BrandProfile
from ...exceptions import CampaignForgeError, InvalidEditError
from ...exports import SIMULATED_NOTICE, artifact_markdown, is_simulated, run_html, run_json
from ...exports import run_markdown as export_markdown
from ...orchestration.state import RunRecord, RunStatus, StepStatus
from ..session import AppSession
from ..views import (
    claim_rows,
    evidence_rows,
    provenance,
    shift_headings,
    step_rows,
    unreadable_notice,
    usage_summary,
)
from .brand_memory import save_brand
from .common import (
    SELECTED_RUN,
    VIEWS,
    choose,
    current_session,
    downloads,
    proof,
    status_text,
    table,
)


def render_inspector() -> None:
    session = current_session()
    st.title("Run Inspector")
    page = session.runs()
    selected = st.session_state.get(SELECTED_RUN)
    by_id = {r.run_id: r for r in page.runs}
    ids = list(by_id)
    if notice := unreadable_notice(page):
        st.warning(notice)
    if isinstance(selected, str) and selected not in ids and session.is_running(selected):
        ids.insert(0, selected)  # started in the background, not yet checkpointed
    if not ids:
        st.info("No runs yet in this session.")
        st.page_link(f"{VIEWS}/new_run.py", label="Start a new run", icon=":material/play_circle:")
        return

    def label(run_id: str) -> str:
        run = by_id.get(run_id)
        if run is None:
            return f"{run_id} (starting)"
        return f"{run_id} - {run.workflow_name} - {run.status.value.replace('_', ' ')}"

    index = ids.index(selected) if selected in ids else 0
    # Streamlit identifies a keyed select box by its key alone, and the browser keeps
    # showing the labels it first received: a run that finished in the background still
    # read "running". A key that changes with the labels makes it redraw them; the
    # selection survives through SELECTED_RUN.
    signature = zlib.crc32("\n".join(label(i) for i in ids).encode("utf-8"))
    run_id = choose(
        "Run", ids, index=index, format_func=label, key=f"inspector-run-{signature:08x}"
    )
    if run_id is None:
        return
    st.session_state[SELECTED_RUN] = run_id
    if session.is_running(run_id):
        _live_progress(session, run_id)
        return
    error = session.error(run_id)
    if error:
        st.error(f"The run stopped with an error: {error}")
    record = session.record(run_id)
    if record is None:
        st.warning("This run has no checkpoint yet.")
        return
    _render_record(session, record)


@st.fragment(run_every=2.0)
def _live_progress(session: AppSession, run_id: str) -> None:
    """Refreshes every two seconds while a background run executes."""
    if not session.is_running(run_id):
        st.rerun()
    record = session.record(run_id)
    st.info("Running. This view refreshes every two seconds.")
    if record is not None:
        st.markdown(f"**{record.definition.name}**: {status_text(record.status.value)}")
        proof(record.definition, record.steps)
        table(step_rows(record), max_rows=20)


def _render_record(session: AppSession, record: RunRecord) -> None:
    run_id = record.run_id
    if is_simulated(record):
        st.warning(SIMULATED_NOTICE)
    st.markdown(
        f"**{record.definition.name}**: {status_text(record.status.value)}  \n"
        f":gray[Workflow {record.definition.id}, run {run_id}]"
    )
    if record.status_reason:
        st.text(record.status_reason)
    if record.resume_after:
        st.caption(f"The provider suggests resuming after about {record.resume_after:.0f} s.")
    _render_actions(session, record)
    usage = usage_summary(record)
    cols = st.columns(3)
    cols[0].metric("Steps finished", usage["steps finished"])
    cols[1].metric("Model calls", usage["model calls"])
    cols[2].metric("Tokens", f"{usage['total tokens']:,}")

    st.subheader("Workflow")
    proof(record.definition, record.steps)
    table(step_rows(record), max_rows=20)
    with st.expander("Step notes and errors"):
        for step in record.definition.steps:
            state = record.steps[step.id]
            lines = [*state.notes, *([f"error: {state.error}"] if state.error else [])]
            if lines:
                st.markdown(f"**{step.id}**")
                st.text("\n".join(lines))

    outputs = record.outputs()
    if outputs:
        st.subheader("Deliverables")
        for tab, (name, artifact) in zip(
            st.tabs([n.replace("_", " ").title() for n in outputs]), outputs.items(), strict=True
        ):
            with tab:
                # Each deliverable is a sheet of its own. Its headings start below the
                # page's, so a report's title does not outrank the page.
                with st.container(border=True):
                    st.markdown(shift_headings(artifact_markdown(artifact), 3))
                if artifact.claims:
                    with st.expander(f"Claims ({len(artifact.claims)})"):
                        table(claim_rows(artifact))
                if artifact.evidence:
                    with st.expander(f"Evidence ({len(artifact.evidence)})"):
                        table(evidence_rows(artifact))
                with st.expander("Provenance"):
                    st.json(provenance(artifact))
                is_brand = name == "brand" and artifact.kind == BRAND_KIND
                if is_brand and st.button(
                    "Save this brand to Brand Memory", key=f"save-brand-{run_id}"
                ):
                    save_brand(session, partial(artifact.as_model, BrandProfile))

    st.subheader("Download")
    downloads(
        [
            ("Markdown", export_markdown(record), f"{run_id}.md", "text/markdown", f"md-{run_id}"),
            ("JSON", run_json(record), f"{run_id}.json", "application/json", f"json-{run_id}"),
            ("HTML", run_html(record), f"{run_id}.html", "text/html", f"html-{run_id}"),
        ]
    )


def _render_actions(session: AppSession, record: RunRecord) -> None:
    run_id = record.run_id
    waiting = [
        s
        for s in record.definition.steps
        if record.steps[s.id].status is StepStatus.WAITING_FOR_APPROVAL
    ]
    for step in waiting:
        step_id = step.id
        st.warning(f"Step **{step_id}** is waiting for your approval.")
        artifact = record.artifacts[str(record.steps[step_id].artifact_id)]
        with st.container(border=True):
            st.markdown(shift_headings(artifact_markdown(artifact), 3))
        comment = st.text_input("Comment (optional)", key=f"comment-{run_id}-{step_id}")
        cols = st.columns(3)
        if cols[0].button("Approve", type="primary", key=f"approve-{run_id}-{step_id}"):
            _act(partial(session.approve, run_id, step_id, approved=True, comment=comment))
        if cols[1].button("Reject (cancels the run)", key=f"reject-{run_id}-{step_id}"):
            _act(partial(session.approve, run_id, step_id, approved=False, comment=comment))
        with st.expander("Change the text before you approve it"):
            st.write(
                "Edit the values and keep the names of the fields. The limits of each platform "
                "and the brand's banned terms still apply."
            )
            edited = st.text_area(
                "Deliverable (JSON)",
                value=json.dumps(artifact.data, indent=2, ensure_ascii=False),
                height=360,
                key=f"edit-{run_id}-{step_id}",
            )
            if st.button("Approve with these changes", key=f"approve-edit-{run_id}-{step_id}"):
                _act(partial(_approve_edited, session, run_id, step_id, edited, comment))
    resumable = record.status in (RunStatus.PAUSED, RunStatus.FAILED)
    active = (RunStatus.PAUSED, RunStatus.WAITING_FOR_APPROVAL, RunStatus.FAILED)
    if not (resumable or record.status in active):
        return  # no empty row of columns: stacked on a phone, it leaves a gap
    cols = st.columns(3)
    if resumable and cols[0].button("Resume from checkpoint", key=f"resume-{run_id}"):
        _act(lambda: session.resume(run_id))
    if record.status in active and cols[1].button("Cancel run", key=f"cancel-{run_id}"):
        _act(lambda: session.cancel(run_id))


def _approve_edited(
    session: AppSession, run_id: str, step_id: str, text: str, comment: str
) -> None:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InvalidEditError([f"this is not valid JSON ({exc})"]) from None
    if not isinstance(data, dict):
        raise InvalidEditError(["the text must stay one JSON object, in { }"])
    session.approve(run_id, step_id, approved=True, comment=comment, edited_data=data)


def _act(action: Callable[[], object]) -> None:
    try:
        action()
    except CampaignForgeError as exc:
        st.error(str(exc))
        return
    st.rerun()
