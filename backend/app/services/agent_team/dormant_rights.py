"""Shared policy for calculations whose public-source rights are not approved.

This is intentionally a low-level, provider-free policy seam.  The deterministic
prefix uses it before dispatching a calculation builder; N4 uses the same keys
when validating a frozen served subset.  The live runner has a compatibility copy
until its separately owned consolidation lands.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
    ToolResult,
)
from app.services.agent_team.llm_clients.contracts import AgentTeamRole


@dataclass(frozen=True)
class P36DormantRightsPolicy:
    tool_name: str
    caveat_code: str
    evidence_ref: str


P36_DORMANT_RIGHTS_POLICY: dict[str, P36DormantRightsPolicy] = {
    "calc_financial_ratios": P36DormantRightsPolicy(
        tool_name="calc_financial_ratios",
        caveat_code="source_rights_not_approved",
        evidence_ref="public_fundamentals_snapshot",
    ),
    "calc_period_change": P36DormantRightsPolicy(
        tool_name="calc_period_change",
        caveat_code="source_rights_not_approved",
        evidence_ref="public_fundamentals_snapshot",
    ),
    "calc_macro_series_change": P36DormantRightsPolicy(
        tool_name="calc_macro_series_change",
        caveat_code="source_rights_not_approved",
        evidence_ref="fred_macro_series_snapshot",
    ),
}

_P36_DORMANT_METHOD_LABELS = {
    "calc_financial_ratios": "Frozen reported-statement ratio calculation",
    "calc_period_change": "Frozen reported-statement period comparison",
    "calc_macro_series_change": "Frozen macro-series comparison",
}


def p36_dormant_rights_result(*, tool_name: str, role_name: AgentTeamRole) -> ToolResult:
    """Return the value-free V2 envelope for one dormant calculation."""

    policy = P36_DORMANT_RIGHTS_POLICY.get(tool_name)
    if policy is None:
        raise ValueError("calculation is not source-rights dormant")
    caveats = (policy.caveat_code,)
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,
        status="unavailable",
        evidence_tier="public",
        data_mode="public",
        source_key="frozen_saved_evidence_calculations",
        source_label="Frozen saved-evidence calculations",
        availability="not_available",
        caveat_codes=caveats,
        evidence_refs=(policy.evidence_ref,),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": (policy.evidence_ref,),
            "value_labels": (),
            "method_label": _P36_DORMANT_METHOD_LABELS[tool_name],
            "as_of_labels": ("saved review time",),
            "caveats": caveats,
            "outcome": "unable_to_verify",
            "invocation_args": {},
        },
        provenance="frozen_saved_evidence",
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
