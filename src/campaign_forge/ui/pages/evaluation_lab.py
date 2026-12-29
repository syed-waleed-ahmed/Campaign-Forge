"""Evaluation Lab: a dataset through a workflow, compared with its baseline."""

from __future__ import annotations

import streamlit as st

from ... import __version__
from ...orchestration.factory import simulated_engine
from ...orchestration.templates import BUILTIN_TEMPLATES, get_template
from ...services.lab import (
    BUNDLED_DATASETS,
    BenchmarkReport,
    bundled_baseline,
    compare,
    load_dataset,
    run_benchmark,
)
from ..views import template_label
from .claim_rules import render_claim_rules
from .common import choose, current_session, downloads

LAB_REPORT = "campaign_forge_lab_report"


def render_evaluation_lab() -> None:
    session = current_session()
    st.title("Evaluation Lab")
    st.write(
        "Run a dataset through a workflow. Every output is scored with the deterministic "
        "checks the critic uses (schema, injection canaries, grounding, labeled claims, "
        "citations, platform limits). The run is compared with the bundled baseline."
    )
    dataset = choose(
        "Dataset",
        list(BUNDLED_DATASETS),
        key="lab-dataset",
        format_func=lambda d: {
            "corpus": "Corpus (10 varied briefs)",
            "injection": "Injection (14 attacks)",
        }.get(d, d),
    )
    workflow = choose(
        "Workflow",
        list(BUILTIN_TEMPLATES),
        key="lab-workflow",
        format_func=template_label,
    )
    if dataset is None or workflow is None:
        return
    name, cases = load_dataset(dataset)
    ids = [c.id for c in cases]
    live = False
    if session.mode == "live":
        st.caption(
            "Benchmarks are simulated in the public app; live benchmarks run in local mode, "
            "where the quota is your own."
        )
    if session.mode == "local":
        live = st.toggle(
            "Run live against your provider (real benchmark; uses quota and takes minutes "
            "per case)",
            key="lab-live",
        )
    chosen = st.multiselect(
        "Cases", ids, default=ids[:1] if live else ids, key=f"lab-cases-{dataset}-{live}"
    )
    if st.button("Run benchmark", type="primary", key="lab-run", disabled=not chosen):
        engine = session.engine if live else simulated_engine()
        selected = [c for c in cases if c.id in set(chosen)]
        with st.spinner(f"Running {len(selected)} case(s)..."):
            report = run_benchmark(
                engine, get_template(workflow), selected, dataset=name, version=__version__
            )
        st.session_state[LAB_REPORT] = report.model_dump_json()
    raw = st.session_state.get(LAB_REPORT)
    if isinstance(raw, str):
        _render_benchmark(BenchmarkReport.model_validate_json(raw))
    render_claim_rules()


def _render_benchmark(report: BenchmarkReport) -> None:
    s = report.summary
    if report.mode == "simulated":
        st.warning(
            "SIMULATED benchmark: the offline responder answered, so this measures the "
            "workflow's contracts and checks, not a model's quality."
        )
    cols = st.columns(4)
    cols[0].metric("Passed", f"{s.passed}/{s.cases}")
    cols[1].metric("Calls per case", f"{s.avg_calls:.1f}")
    cols[2].metric("Tokens per case", f"{s.avg_tokens:,.0f}")
    cols[3].metric("Retries", s.retries)
    st.caption(
        f"{report.workflow} on {report.dataset}, {report.started_at:%Y-%m-%d %H:%M} UTC; "
        f"provider {report.provider}; models "
        + ", ".join(f"{k} {v}" for k, v in report.models.items())
        + f"; estimated cost ${s.estimated_cost_usd:.2f}"
    )
    st.dataframe(
        [
            {
                "case": r.id,
                "category": r.category,
                "result": "pass" if r.passed else "FAIL",
                "seconds": r.duration_s,
                "calls": r.llm_calls,
                "tokens": r.tokens,
                "retries": r.retries,
                "review": r.review_score,
                "problem": r.problem(),
            }
            for r in report.results
        ],
        hide_index=True,
    )
    baseline = bundled_baseline(report.workflow.split("@")[0], report.dataset)
    if baseline is None:
        st.caption("No bundled baseline exists for this workflow and dataset.")
    elif len(report.results) != baseline.summary.cases:
        st.caption("The bundled baseline covers every case; run them all to compare.")
    else:
        regressions = compare(report, baseline)
        if regressions:
            st.error(
                "Regressions against the baseline:\n\n" + "\n".join(f"- {r}" for r in regressions)
            )
        else:
            st.success(f"No regressions against the baseline from {baseline.started_at:%Y-%m-%d}.")
    stem = f"{report.workflow.split('@')[0]}-{report.dataset}"
    downloads(
        [
            (
                "Report (JSON)",
                report.model_dump_json(indent=2),
                f"{stem}.json",
                "application/json",
                "lab-json",
            ),
            ("Report (Markdown)", report.to_markdown(), f"{stem}.md", "text/markdown", "lab-md"),
        ]
    )
