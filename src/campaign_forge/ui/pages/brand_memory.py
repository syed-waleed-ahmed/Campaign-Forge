"""Brand Memory: stored brand profiles and three ways to add one."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import streamlit as st
from pydantic import ValidationError

from ...domain.brand import BRAND_KIND, BrandProfile
from ...exceptions import CampaignForgeError, MemoryNotFoundError
from ...loaders import json_text
from ..session import AppSession
from ..views import errors_of, link_images, parse_brand_json, split_terms
from .common import choose, current_session


def render_brand_memory() -> None:
    session = current_session()
    st.title("Brand Memory")
    st.write(
        "Brand profiles guide every writer and the brand check. Banned terms are enforced: "
        "copy that uses one is rewritten."
    )
    brands = session.memory.list_brands(session.scope)
    if brands:
        name = choose("Stored brands", [b.name for b in brands], key="brand-selected")
        brand = next((b for b in brands if b.name == name), brands[0])
        with st.container(border=True):
            st.markdown(link_images(brand.to_markdown()))
        cols = st.columns(4)
        cols[0].download_button(
            "Download JSON",
            brand.model_dump_json(indent=2),
            f"{brand.slug}.json",
            "application/json",
            key="brand-download",
        )
        if cols[1].button("Delete brand", key="brand-delete"):
            try:
                session.memory.delete_brand(session.scope, brand.name)
            except MemoryNotFoundError as exc:
                st.error(str(exc))
            st.rerun()
    else:
        st.info(
            "No brands stored yet. Write one below, upload a JSON profile, or save one from "
            "a brand-kit run."
        )

    st.subheader("Add a brand")
    form_tab, upload_tab, run_tab = st.tabs(["Write one", "Upload JSON", "From a run"])
    with form_tab, st.form("brand-form"):
        fields = {
            "name": st.text_input("Name"),
            "voice": st.text_area("Voice (2-3 sentences)"),
            "tone_words": st.text_input("Tone words (comma-separated)"),
            "audience": st.text_input("Audience"),
            "values": st.text_input("Values (comma-separated)"),
            "guidelines": st.text_area("Always (one per line)"),
            "avoid": st.text_area("Never (one per line)"),
            "preferred_terms": st.text_input("Preferred terms (comma-separated)"),
            "banned_terms": st.text_input("Banned terms (comma-separated)"),
            "visual_style": st.text_input("Visual style"),
        }
        if st.form_submit_button("Save brand"):
            lists = {"tone_words", "values", "guidelines", "avoid"}
            lists |= {"preferred_terms", "banned_terms"}
            data: dict[str, Any] = {
                k: split_terms(v) if k in lists else v for k, v in fields.items()
            }
            save_brand(session, lambda: BrandProfile.model_validate(data))
    with upload_tab:
        uploaded = st.file_uploader("Brand profile (JSON)", type=["json"], key="brand-upload")
        if uploaded is not None and st.button("Save uploaded brand", key="brand-save-upload"):
            save_brand(
                session, lambda: parse_brand_json(json_text(uploaded.getvalue(), uploaded.name))
            )
    with run_tab:
        candidates = [r for r in session.runs().runs if BRAND_KIND in r.outputs.values()]
        if not candidates:
            st.info("Run the brand-kit workflow to create a brand profile.")
        else:
            run_id = choose("Run", [r.run_id for r in candidates], key="brand-run")
            if st.button("Save the run's brand", key="brand-save-run") and run_id:
                save_brand(session, lambda: _brand_of_run(session, run_id))


def _brand_of_run(session: AppSession, run_id: str) -> BrandProfile:
    outputs = session.service.engine.get(run_id, scope=session.scope).outputs()
    return next(a for a in outputs.values() if a.kind == BRAND_KIND).as_model(BrandProfile)


def save_brand(session: AppSession, build: Callable[[], BrandProfile]) -> None:
    try:
        stored = session.memory.save_brand(session.scope, build())
    except ValidationError as exc:
        st.error("The brand is not valid:\n\n" + "\n".join(f"- {e}" for e in errors_of(exc)))
        return
    except CampaignForgeError as exc:
        st.error(str(exc))
        return
    st.success(f"Saved brand {stored.name}.")
