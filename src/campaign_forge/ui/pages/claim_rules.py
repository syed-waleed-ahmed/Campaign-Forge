"""The part of the Evaluation Lab that measures the word rules for claims (ADR-058)."""

from __future__ import annotations

import streamlit as st

from ...domain.language import language_name
from ...evaluation.claims import SAME_AUTHOR, load_claim_texts, measure_claims

_STATES = {
    "on": "They are in use.",
    "off": "They are switched off until someone who speaks the language well has read them.",
    "none": "",
}


def render_claim_rules() -> None:
    st.header("Word rules for claims")
    st.write(
        "These rules find phrases that need proof before you publish them. Here they read "
        "labelled sentences: risky ones, and ordinary ones that they must leave alone. "
        f"{SAME_AUTHOR}"
    )
    for score in measure_claims(load_claim_texts()):
        total = score.total
        st.subheader(language_name(score.language))
        st.write(
            f"{_STATES[score.rules]} They found {total.found} of {total.risky} risky phrases and "
            f"raised {total.false_alarms} false alarm(s) in {total.risky + score.ordinary} "
            "sentences."
        )
        st.dataframe(
            [
                {
                    "kind": row.category,
                    "risky": row.risky,
                    "found": row.found,
                    "false alarms": row.false_alarms,
                    "precision": row.precision,
                    "recall": row.recall,
                }
                for row in score.categories
            ],
            hide_index=True,
        )
        if score.missed or score.mistaken:
            with st.expander("What the rules get wrong"):
                st.markdown(
                    "\n".join(
                        [f"- Missed: {text}" for text in score.missed]
                        + [f"- False alarm: {text}" for text in score.mistaken]
                    )
                )
