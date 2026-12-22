"""Campaign Forge: the Streamlit app (run with ``streamlit run app/streamlit_app.py``).

The app starts in demo mode with no keys: every agent is answered by a simulated
responder and nothing is stored on the server. Set ``CF_UI_MODE=local`` to use
your configured provider and the CLI's run store and memory.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Run from a checkout without installing the package (e.g. on Streamlit Community Cloud).
_SRC = Path(__file__).resolve().parents[1] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import streamlit as st  # noqa: E402

from campaign_forge.ui.reload import reload_if_stale  # noqa: E402

# Before anything below imports the rest of the package.
if reload_if_stale(_SRC):
    # The shared deployment was made by the old code. Its daily live-run count starts
    # again, as it does after a reboot.
    st.cache_resource.clear()
    st.cache_data.clear()

from campaign_forge.ui.pages import navigation, render_sidebar  # noqa: E402

st.set_page_config(page_title="Campaign Forge", layout="wide")
# A CSS file only: Streamlit puts it in a <style> tag that takes no space on the page.
st.html(Path(__file__).with_name("style.css"))
page = navigation()
render_sidebar()
page.run()
