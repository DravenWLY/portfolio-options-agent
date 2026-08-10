"""v2 active end-to-end through the runner boundary.

Two literal "p36_calc_envelope_v1" comparisons caused two separate multi-cycle
failures: one in the frozen-artifact schema selector, one in the prompt envelope
projector. The second silently routed v2 calculations down the GENERIC envelope
with allow_p36_calculation_values False, so validate_tool_payload rejected their
values and the risk prompt collapsed from ~3991 characters to 94 -- the whole
evidence envelope gone, every analyst withheld. These lock both paths.
"""

import re

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)

RISK_TOOLS = ("calc_exposure_delta", "calc_cash_impact", "calc_concentration_metrics", "calc_freshness_inventory")
INTERNAL_IDENTITY_TOKENS = ("slot_id", "evslot_", "invocation_args", "calculation_slot_ref", "carrier_ref")


def _risk_results(version: str):
    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=tool, requesting_role="risk_management_agent"),
            evidence=evidence,
            registry=registry,
            contract_version=version,
        )
        for tool in RISK_TOOLS
    )


@pytest.mark.parametrize(
    "version", (P36_CALC_TOOL_CONTRACT_VERSION_V1, P36_CALC_TOOL_CONTRACT_VERSION_V2)
)
def test_every_supported_version_uses_the_reviewed_calculation_envelope(version: str) -> None:
    """A v1-only literal sent v2 down the generic path and lost the envelope."""

    for result in _risk_results(version):
        envelope = runner._prompt_tool_result_envelope(result)
        # The reviewed calculation envelope is keyed by opaque calculation_id and
        # carries "values"; the generic envelope has neither.
        assert "calculation_id" in envelope, f"{result.tool_name} took the generic path at {version}"
        assert envelope["values"], f"{result.tool_name} lost its values at {version}"


@pytest.mark.parametrize(
    "version", (P36_CALC_TOOL_CONTRACT_VERSION_V1, P36_CALC_TOOL_CONTRACT_VERSION_V2)
)
def test_risk_prompt_keeps_its_evidence_envelope_at_every_version(version: str) -> None:
    results = _risk_results(version)
    request = runner._p36_risk_provider_request(
        results,
        evidence_refs=("trade_intent_summary",),
        provider=foundation._P36RiskLoopProvider(note_sequence=("{}",)),
        iteration=1,
    )
    payload = " ".join(message.content for message in request.messages)

    # The collapse signature was 94 characters; a real envelope is thousands.
    assert len(payload) > 1000, f"prompt collapsed to {len(payload)} characters at {version}"
    # Opaque calculation ids only -- the raw tool names must NOT be in the prompt.
    for tool in RISK_TOOLS:
        assert tool not in payload
    assert any(calculation_id in payload for calculation_id in runner.P36_RISK_CALC_TOOL_IDS)


def test_v2_prompt_never_carries_internal_slot_or_carrier_identity() -> None:
    results = _risk_results(P36_CALC_TOOL_CONTRACT_VERSION_V2)
    assert {result.contract_version for result in results} == {P36_CALC_TOOL_CONTRACT_VERSION_V2}

    request = runner._p36_risk_provider_request(
        results,
        evidence_refs=("trade_intent_summary",),
        provider=foundation._P36RiskLoopProvider(note_sequence=("{}",)),
        iteration=1,
    )
    payload = " ".join(message.content for message in request.messages)
    for token in INTERNAL_IDENTITY_TOKENS:
        assert token not in payload, f"{token} reached the model payload"


def test_runner_holds_no_literal_calculation_version_string() -> None:
    """Both regressions were a hardcoded version literal. Version decisions must
    read the authoritative supported set, never a string comparison.
    """

    with open(runner.__file__, encoding="utf-8") as handle:
        source = handle.read()
    literals = re.findall(r'"p36_calc_envelope_v[12]"', source)
    assert not literals, f"runner compares calculation versions by literal: {literals}"
