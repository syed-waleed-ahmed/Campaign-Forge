"""The fact checker, and the rules that the critic (:mod:`.critic`) applies to every text."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.provenance import Basis, Evidence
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


class FactCheckerAgent:
    """Checks every externally sourced claim against the evidence it cites.

    The model only returns a verdict per numbered claim. Code maps the verdicts back
    to the claims, so the model cannot rewrite the claims it judges. The counts are
    computed by code. With no external claims, no model call is made.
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
                if claim.basis is Basis.EXTERNAL_SOURCE and entry not in claims:
                    claims.append(entry)
        if not claims:
            return agent_output(
                self.spec,
                FactCheck(claims=[]),
                (),
                notes=("nothing to check: no externally sourced claims",),
            )

        blocks = []
        for index, (statement, ids) in enumerate(claims):
            cited = (
                "\n".join(
                    f"[{eid}] {' '.join(evidence[eid].excerpt.split())[:500]}"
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
