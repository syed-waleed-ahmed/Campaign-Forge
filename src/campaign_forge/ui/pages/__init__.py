"""The Streamlit pages (the ``[ui]`` extra). Imported only by the app in ``app/``.

Layout only, one module per page: state and data come from
:mod:`campaign_forge.ui.session` and :mod:`campaign_forge.ui.views`.

Rules every page follows:

* **Demo output is labeled SIMULATED** wherever it appears.
* **Nothing runs without approval.** New Run shows the plan (graph, steps,
  budget) and starts only on an explicit "Approve and run".
* **No hidden reasoning.** Pages show validated artifacts, code-written notes and
  error messages, never a model's private reasoning (providers strip it).
* **Model text is rendered without raw HTML.** Streamlit's Markdown escapes
  HTML; the HTML export disables it too.
* **Live mode is capped and keys stay in the session** (ADR-037). A visitor's key
  is read from a masked field that clears on submit, held only by the live
  session object, and never shown, logged or stored.
"""

from __future__ import annotations

from .agents import render_agents
from .brand_memory import render_brand_memory
from .dashboard import render_dashboard
from .evaluation_lab import render_evaluation_lab
from .history import render_history
from .inspector import render_inspector
from .menu import navigation, render_sidebar
from .new_run import render_new_run, render_studio
from .settings import render_settings
from .workflow_builder import render_workflow_builder

__all__ = [
    "navigation",
    "render_agents",
    "render_brand_memory",
    "render_dashboard",
    "render_evaluation_lab",
    "render_history",
    "render_inspector",
    "render_new_run",
    "render_settings",
    "render_sidebar",
    "render_studio",
    "render_workflow_builder",
]
