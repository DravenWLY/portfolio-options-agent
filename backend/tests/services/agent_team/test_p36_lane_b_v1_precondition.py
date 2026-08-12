"""The v1 pre-dispatch guard, proven at the PATH level.

A guard that exists and is tested but is never invoked is not a guard:
function-level proof of "zero provider calls on v1" is not path-level proof. The
provider here raises if complete() is reached at all, so reaching the model is a
test failure rather than an assertion about a counter.
"""

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)

ROLE_TOOLS = {
    "risk_management_agent": ("calc_exposure_delta", "calc_cash_impact", "calc_freshness_inventory"),
    "technical_analyst": ("calc_ma_relationships", "calc_drawdown_stats", "calc_freshness_inventory"),
    "fundamentals_analyst": ("calc_period_change", "calc_financial_ratios", "calc_freshness_inventory"),
    "news_analyst": ("calc_event_window", "calc_macro_series_change", "calc_freshness_inventory"),
}


class _ProviderThatMustNotBeCalled:
    provider_name = "must_not_be_called"
    model = "must_not_be_called"

    def complete(self, request):  # pragma: no cover - reaching this IS the failure
        raise AssertionError("provider.complete was called on a v1 calculation path")


def _results(role_name: str, version: str):
    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=tool, requesting_role=role_name),
            evidence=evidence,
            registry=registry,
            contract_version=version,
        )
        for tool in ROLE_TOOLS[role_name]
    )


def test_precondition_returns_the_closed_code_without_absence_prose() -> None:
    v1 = _results("risk_management_agent", P36_CALC_TOOL_CONTRACT_VERSION_V1)
    v2 = _results("risk_management_agent", P36_CALC_TOOL_CONTRACT_VERSION_V2)

    code = runner.n4_track3_v1_precondition(v1)
    assert code == "note_fact_contract"
    # The evidence may exist and merely lack slot identity, so the terminal must
    # not claim it was absent.
    for absence_word in ("absent", "unavailable", "missing", "no_evidence"):
        assert absence_word not in code
    assert runner.n4_track3_v1_precondition(v2) is None


@pytest.mark.parametrize("role_name", sorted(ROLE_TOOLS))
def test_v1_results_make_zero_provider_calls_on_the_track3_analyst_paths(role_name: str) -> None:
    deterministic = foundation._k3_deterministic_role(role_name)

    loop = (
        runner._run_p36_risk_loop
        if role_name == "risk_management_agent"
        else runner._run_p36_public_role_loop
    )
    finding_set, results, provider_runs = loop(
        deterministic,
        _results(role_name, P36_CALC_TOOL_CONTRACT_VERSION_V1),
        evidence=foundation._public_calculation_evidence(include_eod=True),
        registry=default_tool_registry(),
        provider=_ProviderThatMustNotBeCalled(),
        market_context=None,
    )

    assert results == ()
    assert provider_runs == ()
    assert finding_set.analysis_status != "accepted"
    assert finding_set.analyst_note_failure_code == "note_fact_contract"


def test_pm_path_guards_before_dispatch_with_zero_provider_calls() -> None:
    """The PM receives calculation results DIRECTLY, not composed sections only,
    so it needs the same guard. Its code lives in P36PmGateFailureCode, which is
    a different closed set from the analyst one.
    """

    result = runner._run_p36_pm_loop(
        (),
        _results("risk_management_agent", P36_CALC_TOOL_CONTRACT_VERSION_V1),
        evidence=foundation._public_calculation_evidence(include_eod=True),
        registry=default_tool_registry(),
        provider=_ProviderThatMustNotBeCalled(),
        market_context=None,
    )

    assert result.synthesis is None
    assert result.tool_results == ()
    assert result.provider_runs == ()
    assert result.gate_failure_code == "note_fact_contract"
