"""Focused regressions for source-rights-dormant deterministic calculations."""

from __future__ import annotations

import pytest

from app.services.agent_team.dormant_rights import (
    P36_DORMANT_RIGHTS_POLICY,
    p36_dormant_rights_result,
)
from app.services.agent_team.n4_basis import P36_N4_DORMANT_CALCULATION_TOOLS
from app.services.agent_team.orchestration import calculation_prefix
from app.services.agent_team.orchestration.calculation_prefix import build_p36_calculation_prefix
from app.services.agent_team.orchestration.deterministic_figures import p36_deterministic_figure_rows
from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSION_V2
from tests.services.agent_team import test_p36_calculation_foundation as foundation


def test_shared_policy_has_exact_reviewed_dormant_tools() -> None:
    assert set(P36_DORMANT_RIGHTS_POLICY) == {
        "calc_financial_ratios",
        "calc_period_change",
        "calc_macro_series_change",
    }
    assert P36_N4_DORMANT_CALCULATION_TOOLS == frozenset(P36_DORMANT_RIGHTS_POLICY)
    assert {policy.caveat_code for policy in P36_DORMANT_RIGHTS_POLICY.values()} == {
        "source_rights_not_approved"
    }


@pytest.mark.parametrize(
    ("tool_name", "role_name", "evidence_ref"),
    (
        ("calc_financial_ratios", "fundamentals_analyst", "public_fundamentals_snapshot"),
        ("calc_period_change", "fundamentals_analyst", "public_fundamentals_snapshot"),
        ("calc_macro_series_change", "news_analyst", "fred_macro_series_snapshot"),
    ),
)
def test_dormant_result_is_v2_unavailable_and_value_free(
    tool_name: str,
    role_name: str,
    evidence_ref: str,
) -> None:
    result = p36_dormant_rights_result(tool_name=tool_name, role_name=role_name)  # type: ignore[arg-type]

    assert result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
    assert result.status == "unavailable"
    assert result.availability == "not_available"
    assert result.caveat_codes == ("source_rights_not_approved",)
    assert result.evidence_refs == (evidence_ref,)
    assert result.summary_payload["value_labels"] == ()
    assert result.summary_payload["invocation_args"] == {}
    assert result.payload == {}


def test_prefix_never_executes_dormant_calculation_builders(monkeypatch: pytest.MonkeyPatch) -> None:
    evidence = foundation._public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    original_execute = calculation_prefix.execute_tool_request

    def tripwire(request, **kwargs):  # type: ignore[no-untyped-def]
        if request.tool_name in P36_DORMANT_RIGHTS_POLICY:
            raise AssertionError("source-rights-dormant calculation builder was executed")
        return original_execute(request, **kwargs)

    monkeypatch.setattr(calculation_prefix, "execute_tool_request", tripwire)
    results = build_p36_calculation_prefix(evidence)

    dormant = {result.tool_name: result for result in results if result.tool_name in P36_DORMANT_RIGHTS_POLICY}
    assert set(dormant) == set(P36_DORMANT_RIGHTS_POLICY)
    assert all(result.availability == "not_available" for result in dormant.values())
    assert all(result.summary_payload["value_labels"] == () for result in dormant.values())


def test_dormant_results_contribute_no_deterministic_figure_rows() -> None:
    results = tuple(
        p36_dormant_rights_result(tool_name=tool_name, role_name=role_name)  # type: ignore[arg-type]
        for tool_name, role_name in (
            ("calc_financial_ratios", "fundamentals_analyst"),
            ("calc_period_change", "fundamentals_analyst"),
            ("calc_macro_series_change", "news_analyst"),
        )
    )
    assert p36_deterministic_figure_rows(results) == ()
