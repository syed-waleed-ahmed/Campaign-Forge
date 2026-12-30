"""The fact checker, and the rules that the critic (:mod:`.critic`) applies to every text."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.provenance import Evidence
from ...evaluation.checks import CheckResult
from ...providers.base import CompletionRequest, CompletionResponse, ModelClass
from ...providers.profiles import FAKE
from ...providers.router import same_model
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ..schemas import (
    COMPETITORS_KIND,
    FACT_CHECK_KIND,
    MARKET_KIND,
    CheckedClaim,
    FactCheck,
    FactCheckVerdicts,
)
from .common import (
    OPTIONAL_AUDIENCE,
    agent_output,
    make_spec,
)
from .evidence import no_entry_ids

#: Score ceiling when a deterministic critical check fails.
CRITICAL_FAILURE_CAP = 0.4
#: Characters of the text under review that go into one request.
MAX_REVIEW_CHARS = 6000


def judged_own_text(subject: Artifact, answer: CompletionResponse) -> bool:
    """Whether the model that wrote ``subject`` also judged it (a simulated answer never did)."""
    written_by = subject.produced_by.model
    return answer.provider != FAKE.name and same_model(written_by, answer.model)


def own_text_note(subject: Artifact) -> str:
    """The step note for a review by the model that wrote the text."""
    return (
        f"judged by the model that wrote the text ({subject.produced_by.model}): "
        "no other model is set up for the critic"
    )


def checks_text(checks: Sequence[CheckResult]) -> str:
    """The checks by code as a list for the judge."""
    return (
        "\n".join(f"- {c.name}: {'FAILED' if not c.passed else 'ok'} {c.detail}" for c in checks)
        or "- none"
    )


_CHECKABLE = (
    InputSpec(name="competitors", kind=COMPETITORS_KIND, required=False),
    InputSpec(name="market", kind=MARKET_KIND, required=False),
    OPTIONAL_AUDIENCE,
)


#: Characters of an evidence text that go with a claim.
_PASSAGE_CHARS = 500


def _passage(text: str, statement: str) -> str:
    """Of a long evidence text, the part that has the most words of the statement: a claim can
    come from the end of a source."""
    flat = " ".join(text.split())
    if len(flat) <= _PASSAGE_CHARS:
        return flat
    words = set(re.findall(r"\w{4,}", statement.casefold()))
    step = _PASSAGE_CHARS // 2
    parts = [flat[start : start + _PASSAGE_CHARS] for start in range(0, len(flat) - step, step)]
    return max(parts, key=lambda part: sum(word in part.casefold() for word in words))


class FactCheckerAgent:
    """Checks every claim that cites evidence against that evidence.

    The model only returns a verdict per numbered claim. Code maps the verdicts back
    to the claims, so the model cannot rewrite the claims it judges. The counts are
    computed by code. Without a claim that cites something, no model call is made.
    """

    spec = make_spec(
        "fact_checker",
        "Fact checker",
        "Verifies cited claims against their evidence: supported, partly, or unsupported.",
        category=AgentCategory.QUALITY,
        inputs=_CHECKABLE,
        output_kind=FACT_CHECK_KIND,
        capabilities=("fact_checking", "verification"),
        rubric=("accuracy",),
        max_tokens=900,
        model_class=ModelClass.SMALL,
        prompt_version="2",
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        claims: list[tuple[str, tuple[str, ...]]] = []
        evidence: dict[str, Evidence] = {}
        for item in _CHECKABLE:
            artifact = inputs.get(item.name)
            if artifact is None:
                continue
            evidence.update({e.id: e for e in artifact.evidence})
            for claim in artifact.claims:
                entry = (claim.statement, claim.evidence_ids)
                if claim.evidence_ids and entry not in claims:
                    claims.append(entry)
        if not claims:
            return agent_output(
                self.spec,
                FactCheck(claims=[]),
                (),
                notes=("nothing to check: no claim cites a source",),
            )

        blocks = []
        for index, (statement, ids) in enumerate(claims):
            cited = (
                "\n".join(
                    f"[{eid}] {no_entry_ids(_passage(evidence[eid].excerpt, statement))}"
                    for eid in ids
                    if eid in evidence
                )
                or "(cited evidence is missing)"
            )
            blocks.append(f"Claim {index}: {statement}\nEvidence:\n{cited}")
        system = with_untrusted_policy(
            "You are a meticulous fact checker. You judge only whether the quoted evidence "
            "supports each claim, without using outside knowledge. Respond with one JSON object."
        )
        user = (
            f"{frame_untrusted(chr(10).join(blocks), label='claims and evidence')}\n\n"
            "For every claim, decide whether its evidence fully supports it (supported), "
            "partly supports it (partially_supported), or does not support it (unsupported).\n\n"
            'Return ONLY a JSON object: {"verdicts": [{"index": 0, "verdict": "supported", '
            '"note": "..."}]}'
        )
        response = ctx.complete_structured(
            self.spec,
            CompletionRequest.from_prompts(system, user),
            FactCheckVerdicts,
            validation_context={"claim_count": len(claims)},
        )
        by_index = {v.index: v for v in response.value.verdicts}
        checked = [
            CheckedClaim(
                statement=statement,
                evidence_ids=list(ids),
                verdict=by_index[i].verdict if i in by_index else "not_checked",
                note=by_index[i].note if i in by_index else "",
            )
            for i, (statement, ids) in enumerate(claims)
        ]
        result = FactCheck(claims=checked)
        cited_ids = {eid for _, ids in claims for eid in ids}
        return agent_output(
            self.spec,
            result,
            response.responses,
            notes=(result.digest(),),
            evidence=tuple(e for eid, e in evidence.items() if eid in cited_ids),
        )
