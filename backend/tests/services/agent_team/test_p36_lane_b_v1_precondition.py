"""The v1 pre-dispatch guard, proven at the PATH level.

A guard that exists and is tested but is never invoked is not a guard:
function-level proof of "zero provider calls on v1" is not path-level proof. The
provider here raises if complete() is reached at all, so reaching the model is a
test failure rather than an assertion about a counter.
"""

from datetime import UTC, datetime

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
    # Its OWN structural code. note_fact_contract was borrowed and said a fact
    # contract failed when nothing was ever offered or submitted; this says what
    # actually happened -- the envelope had no addressable namespace.
    assert code == "fact_namespace_not_addressable"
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
    assert finding_set.analyst_note_failure_code == "fact_namespace_not_addressable"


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
    assert result.gate_failure_code == "fact_namespace_not_addressable"


def test_the_precondition_code_is_structural_not_a_fact_contract_failure() -> None:
    """It says what happened: the envelope had no addressable namespace.

    The borrowed note_fact_contract said a fact contract failed when nothing was
    ever offered or submitted, and it forced a choice between freezing a code with
    no cause or attributing a cause that did not occur. Its own code removes the
    choice, which is what let the schema invariant become total.
    """

    from app.schemas.reports import SavedToolMediatedRoleFindingSetRead

    v1 = _results("risk_management_agent", P36_CALC_TOOL_CONTRACT_VERSION_V1)
    code = runner.n4_track3_v1_precondition(v1)

    assert code == "fact_namespace_not_addressable"
    # It covers no provider, source, data, timeout, quota or environmental cause.
    for foreign in ("provider", "timeout", "quota", "rate_limit", "source", "unavailable_after_offer"):
        assert foreign not in code
    # It carries no cause, and the schema accepts exactly that.
    frozen = SavedToolMediatedRoleFindingSetRead(
        role_name="risk_management_agent",
        role_status="validation_failed",
        findings=(),
        warning_codes=(),
        analysis_status="withheld_by_review",
        analyst_note_failure_code=code,
    )
    assert frozen.fact_contract_failure_counts == ()


def test_the_pm_precondition_emits_the_structural_code_through_the_boundary() -> None:
    """PM emits the same structural code, and mints it through the runtime
    boundary rather than assigning it directly.
    """

    from app.schemas.reports import p36_pm_gate_failure_code

    # ROLE_TOOLS has no PM entry; the PM loop receives the analyst-side results,
    # so the precondition sees the same v1 envelope either way.
    v1 = _results("risk_management_agent", P36_CALC_TOOL_CONTRACT_VERSION_V1)
    code = runner.n4_track3_v1_precondition(v1)

    assert code == "fact_namespace_not_addressable"
    assert p36_pm_gate_failure_code(code) == code
