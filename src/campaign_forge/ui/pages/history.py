"""History: earlier runs, remembered campaigns and notes."""

from __future__ import annotations

import streamlit as st

from ...exceptions import CampaignForgeError
from ..views import run_rows, unreadable_notice
from .common import choose, current_session, open_run, table


def render_history() -> None:
    session = current_session()
    st.title("History")
    if session.mode != "local":
        st.caption("History lasts only as long as this browser session.")
    runs_tab, campaigns_tab, notes_tab = st.tabs(["Runs", "Campaign history", "Notes"])
    with runs_tab:
        page = session.runs()
        runs = page.runs
        if notice := unreadable_notice(page):
            st.warning(notice)
        if not runs:
            st.info("No runs yet.")
        else:
            table(run_rows(runs))
            run_id = choose("Run", [r.run_id for r in runs], key="history-run")
            if st.button("Open in Run Inspector", key="history-open") and run_id:
                open_run(run_id)
    with campaigns_tab:
        query = st.text_input("Search past campaigns", key="history-query")
        if query.strip():
            documents = [
                hit.document
                for hit in session.memory.search(session.scope, query, kinds=("campaign",))
            ]
        else:
            documents = session.memory.list_documents(session.scope, kind="campaign")
        if not documents:
            st.info("Completed runs are remembered here.")
        for document in documents:
            with st.expander(f"{document.title} ({document.created_at:%Y-%m-%d %H:%M})"):
                st.text(document.text)
    with notes_tab:
        text = st.text_area("New note", key="history-note")
        if st.button("Save note", key="history-save-note", disabled=not text.strip()):
            title = " ".join(text.split()[:8])[:80]
            try:
                session.memory.add_document(session.scope, "note", title, text)
            except CampaignForgeError as exc:
                st.error(str(exc))
            else:
                st.success("Note saved.")
        for document in session.memory.list_documents(session.scope, kind="note"):
            with st.expander(document.title):
                st.text(document.text)
                if st.button("Delete", key=f"delete-note-{document.id}"):
                    session.memory.delete_document(session.scope, document.id)
                    st.rerun()
