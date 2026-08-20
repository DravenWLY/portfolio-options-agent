from datetime import datetime, timezone

import pytest

from app.schemas.reports import (
    SavedAgentTeamSummaryApiRead,
    SavedN4RoleEvidenceBasisRead,
    SavedToolMediatedRoleFindingSetRead,
    SavedToolMediatedToolResultRead,
)
from app.services.agent_team.auditing.live_report_gates import (
    p36_offerable_fact_rows,
    prompt_fact_labels_for_tool_result,
)
from app.services.agent_team.n4_basis import (
    P36_N4_DORMANT_CALCULATION_TOOLS,
    P36_N4_PUBLIC_CALCULATION_MANIFEST,
    P36_N4_REQUIRED_FUNCTION_ORDER,
    P36_N4_ROLE_FUNCTION_ORDER,
    P36N4OfferedRegistryEntry,
    build_n4_role_evidence_basis,
    validate_n4_role_evidence_basis_pointers,
)
from app.services.agent_team.tools.envelopes import ToolResult


def _result(
    *,
    role_name: str,
    tool_name: str,
    fact_key: str,
    value_label: str = "frozen value",
    availability: str = "available",
    as_of: datetime | None = datetime(2026, 8, 19, tzinfo=timezone.utc),
    caveats: tuple[str, ...] = (),
    extra_value_labels: tuple[dict[str, str], ...] = (),
) -> SavedToolMediatedToolResultRead:
    slot_id = fact_key
    if tool_name == "calc_event_window" and fact_key == "event_date":
        slot_id = "event_date__evslot_0123456789abcdef0123456789abcdef"
    return SavedToolMediatedToolResultRead(
        tool_name=tool_name,
        role_name=role_name,
        status="ok" if availability in {"available", "limited"} else "unavailable",
        evidence_tier="public",
        data_mode="public",
        source_key="saved_evidence",
        source_label="Saved evidence package",
        availability=availability,
        freshness="fresh" if as_of is not None else "unknown",
        as_of=as_of,
        caveat_codes=caveats,
        evidence_refs=("saved_evidence",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("saved_evidence",),
            "value_labels": (
                {"fact_key": fact_key, "slot_id": slot_id, "value_label": value_label, "unit_label": "label"},
                *extra_value_labels,
            ),
            "method_label": "Frozen calculation",
            "as_of_labels": (as_of.date().isoformat(),) if as_of is not None else ("saved review time",),
            "caveats": caveats,
            "outcome": "available" if availability in {"available", "limited"} else "unable_to_verify",
            "invocation_args": {},
        },
        provenance="synthetic",
        latency_ms=0,
        estimated_cost="0",
        is_mock=True,
        contract_version="p36_calc_envelope_v2",
    )


def _entry(
    role_name: str,
    tool_name: str,
    index: int,
    *,
    fact_key: str,
    slot_id: str | None = None,
) -> P36N4OfferedRegistryEntry:
    return P36N4OfferedRegistryEntry(
        role_name,
        tool_name,
        index,
        fact_key,
        slot_id or fact_key,
    )


def test_manifest_pins_the_twelve_role_bound_invocations() -> None:
    assert tuple((entry.role_name, entry.calculation_id, entry.tool_name) for entry in P36_N4_PUBLIC_CALCULATION_MANIFEST) == (
        ("technical_analyst", "C6", "calc_price_range_position"),
        ("technical_analyst", "C7", "calc_return_windows"),
        ("technical_analyst", "C8", "calc_drawdown_stats"),
        ("technical_analyst", "C9", "calc_volatility_stats"),
        ("technical_analyst", "C10", "calc_ma_relationships"),
        ("fundamentals_analyst", "C11", "calc_financial_ratios"),
        ("fundamentals_analyst", "C12", "calc_period_change"),
        ("news_analyst", "C13", "calc_macro_series_change"),
        ("news_analyst", "C14", "calc_event_window"),
        ("technical_analyst", "C15", "calc_freshness_inventory"),
        ("fundamentals_analyst", "C15", "calc_freshness_inventory"),
        ("news_analyst", "C15", "calc_freshness_inventory"),
    )
    assert P36_N4_DORMANT_CALCULATION_TOOLS == {
        "calc_financial_ratios",
        "calc_period_change",
        "calc_macro_series_change",
    }


def test_basis_uses_only_the_exact_served_subset() -> None:
    results = (
        _result(role_name="technical_analyst", tool_name="calc_return_windows", fact_key="return_one_week_percent"),
        _result(role_name="technical_analyst", tool_name="calc_price_range_position", fact_key="range_position_percent"),
    )
    built = build_n4_role_evidence_basis(
        role_name="technical_analyst",
        offered_registry=(_entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_week_percent"),),
        served_tool_result_indices=(0,),
        tool_results=results,
    )
    assert built.outcome == "ready"
    assert built.basis is not None
    assert built.basis.served_tool_result_indices == (0,)
    assert built.basis.eligible_functions == ("window_adequacy",)
    assert built.basis.required_functions == ("window_adequacy",)


def test_basis_required_intersection_uses_the_declared_order() -> None:
    results = (
        _result(role_name="technical_analyst", tool_name="calc_ma_relationships", fact_key="close_vs_sma_fifty"),
        _result(role_name="technical_analyst", tool_name="calc_return_windows", fact_key="return_one_week_percent"),
        _result(role_name="technical_analyst", tool_name="calc_price_range_position", fact_key="range_position_percent"),
    )
    built = build_n4_role_evidence_basis(
        role_name="technical_analyst",
        offered_registry=(
            _entry("technical_analyst", "calc_ma_relationships", 0, fact_key="close_vs_sma_fifty"),
            _entry("technical_analyst", "calc_price_range_position", 2, fact_key="range_position_percent"),
            _entry("technical_analyst", "calc_return_windows", 1, fact_key="return_one_week_percent"),
        ),
        served_tool_result_indices=(0, 1, 2),
        tool_results=results,
    )
    assert built.outcome == "ready"
    assert built.basis is not None
    assert built.basis.eligible_functions == (
        "window_adequacy",
        "verification",
        "range_context",
    )
    assert built.basis.required_functions == ("window_adequacy", "verification")


def test_c14_event_row_without_as_of_is_not_offerable_but_dated_result_is() -> None:
    undated = _result(
        role_name="news_analyst",
        tool_name="calc_event_window",
        fact_key="event_date",
        value_label="2026-08-19",
        as_of=None,
        extra_value_labels=(
            {"fact_key": "event_name", "slot_id": "event_name__evslot_0123456789abcdef0123456789abcdef", "value_label": "Synthetic event", "unit_label": "label"},
        ),
    )
    undated_build = build_n4_role_evidence_basis(
        role_name="news_analyst",
        offered_registry=(
            _entry("news_analyst", "calc_event_window", 0, fact_key="event_date", slot_id="event_date__evslot_0123456789abcdef0123456789abcdef"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(undated,),
    )
    assert undated_build.outcome == "no_evidence"
    assert undated_build.basis is not None and undated_build.basis.eligible_functions == ()

    dated = _result(
        role_name="news_analyst",
        tool_name="calc_event_window",
        fact_key="event_date",
        value_label="2026-08-19",
        extra_value_labels=(
            {"fact_key": "event_name", "slot_id": "event_name__evslot_0123456789abcdef0123456789abcdef", "value_label": "Synthetic event", "unit_label": "label"},
        ),
    )
    dated_build = build_n4_role_evidence_basis(
        role_name="news_analyst",
        offered_registry=(
            _entry("news_analyst", "calc_event_window", 0, fact_key="event_date", slot_id="event_date__evslot_0123456789abcdef0123456789abcdef"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(dated,),
    )
    assert dated_build.outcome == "ready"
    assert dated_build.basis is not None and dated_build.basis.eligible_functions == ("record_composition", "verification")
    reader_rows = p36_offerable_fact_rows(
        prompt_fact_labels_for_tool_result(ToolResult(**dated.model_dump(mode="python")))
    )
    assert any(row.get("slot_id") == "event_date__evslot_0123456789abcdef0123456789abcdef" for row in reader_rows)


def test_undated_c15_fundamentals_is_empty_no_evidence() -> None:
    result = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_freshness_inventory",
        fact_key="dominant_limitation",
        as_of=None,
    )
    built = build_n4_role_evidence_basis(
        role_name="fundamentals_analyst",
        offered_registry=(
            _entry("fundamentals_analyst", "calc_freshness_inventory", 0, fact_key="dominant_limitation"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "no_evidence"
    assert built.basis is not None
    assert built.basis.eligible_functions == ()
    assert built.basis.required_functions == ()


def test_dated_c15_fundamentals_is_offerable() -> None:
    result = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_freshness_inventory",
        fact_key="dominant_limitation",
    )
    built = build_n4_role_evidence_basis(
        role_name="fundamentals_analyst",
        offered_registry=(
            _entry("fundamentals_analyst", "calc_freshness_inventory", 0, fact_key="dominant_limitation"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "ready"
    assert built.basis is not None and built.basis.eligible_functions == ("dominant_limitation",)


def test_dormant_source_rights_never_create_an_eligible_function() -> None:
    result = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_financial_ratios",
        fact_key="gross_margin_percent",
        availability="not_available",
        as_of=None,
        caveats=("source_rights_not_approved",),
    )
    built = build_n4_role_evidence_basis(
        role_name="fundamentals_analyst",
        offered_registry=(
            _entry("fundamentals_analyst", "calc_financial_ratios", 0, fact_key="gross_margin_percent"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "no_evidence"
    assert built.basis is not None and built.basis.eligible_functions == ()


def test_dormant_available_conflict_fails_closed() -> None:
    dormant = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_financial_ratios",
        fact_key="gross_margin_percent",
        availability="not_available",
        as_of=None,
        caveats=("source_rights_not_approved",),
    )
    available = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_financial_ratios",
        fact_key="gross_margin_percent",
    )
    with pytest.raises(ValueError, match="conflicting dormant calculation identity"):
        build_n4_role_evidence_basis(
            role_name="fundamentals_analyst",
            offered_registry=(),
            served_tool_result_indices=(0, 1),
            tool_results=(dormant, available),
        )


def test_single_available_dormant_result_fails_closed() -> None:
    available = _result(
        role_name="fundamentals_analyst",
        tool_name="calc_period_change",
        fact_key="statement_metric_label",
    )
    with pytest.raises(ValueError, match="must remain unavailable"):
        build_n4_role_evidence_basis(
            role_name="fundamentals_analyst",
            offered_registry=(),
            served_tool_result_indices=(0,),
            tool_results=(available,),
        )


def test_offered_registry_must_contain_the_exact_anchor_instance() -> None:
    result = _result(
        role_name="technical_analyst",
        tool_name="calc_return_windows",
        fact_key="return_one_week_percent",
        extra_value_labels=(
            {"fact_key": "return_one_month_percent", "slot_id": "return_one_month_percent", "value_label": "1 month", "unit_label": "label"},
        ),
    )
    built = build_n4_role_evidence_basis(
        role_name="technical_analyst",
        offered_registry=(
            _entry(
                "technical_analyst",
                "calc_return_windows",
                0,
                fact_key="return_one_month_percent",
            ),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "no_evidence"
    assert built.basis is not None and built.basis.eligible_functions == ()


def test_fact_level_registry_keeps_non_anchor_facts_and_uses_the_anchor() -> None:
    result = _result(
        role_name="technical_analyst",
        tool_name="calc_return_windows",
        fact_key="return_one_week_percent",
        extra_value_labels=(
            {"fact_key": "return_one_month_percent", "slot_id": "return_one_month_percent", "value_label": "1 month", "unit_label": "label"},
        ),
    )
    built = build_n4_role_evidence_basis(
        role_name="technical_analyst",
        offered_registry=(
            _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_month_percent"),
            _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_week_percent"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "ready"
    assert built.basis is not None and built.basis.eligible_functions == ("window_adequacy",)


def test_multiple_non_anchor_facts_do_not_authorize_a_function() -> None:
    result = _result(
        role_name="technical_analyst",
        tool_name="calc_return_windows",
        fact_key="return_one_month_percent",
        extra_value_labels=(
            {"fact_key": "return_three_month_percent", "slot_id": "return_three_month_percent", "value_label": "3 months", "unit_label": "label"},
        ),
    )
    built = build_n4_role_evidence_basis(
        role_name="technical_analyst",
        offered_registry=(
            _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_month_percent"),
            _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_three_month_percent"),
        ),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "no_evidence"
    assert built.basis is not None and built.basis.eligible_functions == ()


def test_one_event_date_fact_authorizes_both_bound_news_functions() -> None:
    result = _result(
        role_name="news_analyst",
        tool_name="calc_event_window",
        fact_key="event_date",
        extra_value_labels=(
            {"fact_key": "event_name", "slot_id": "event_name__evslot_0123456789abcdef0123456789abcdef", "value_label": "Synthetic event", "unit_label": "label"},
        ),
    )
    event_slot = "event_date__evslot_0123456789abcdef0123456789abcdef"
    built = build_n4_role_evidence_basis(
        role_name="news_analyst",
        offered_registry=(_entry("news_analyst", "calc_event_window", 0, fact_key="event_date", slot_id=event_slot),),
        served_tool_result_indices=(0,),
        tool_results=(result,),
    )
    assert built.outcome == "ready"
    assert built.basis is not None
    assert built.basis.eligible_functions == ("record_composition", "verification")
    assert built.basis.required_functions == ("record_composition", "verification")


def test_fact_level_registry_order_does_not_change_the_frozen_basis() -> None:
    result = _result(
        role_name="technical_analyst",
        tool_name="calc_return_windows",
        fact_key="return_one_week_percent",
        extra_value_labels=(
            {"fact_key": "return_one_month_percent", "slot_id": "return_one_month_percent", "value_label": "1 month", "unit_label": "label"},
        ),
    )
    entries = (
        _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_month_percent"),
        _entry("technical_analyst", "calc_return_windows", 0, fact_key="return_one_week_percent"),
    )
    forward = build_n4_role_evidence_basis(
        role_name="technical_analyst", offered_registry=entries, served_tool_result_indices=(0,), tool_results=(result,)
    )
    reverse = build_n4_role_evidence_basis(
        role_name="technical_analyst", offered_registry=entries[::-1], served_tool_result_indices=(0,), tool_results=(result,)
    )
    assert forward == reverse


def test_basis_pointer_validation_is_shape_only_and_artifact_local() -> None:
    basis = SavedN4RoleEvidenceBasisRead(
        role_name="technical_analyst",
        served_tool_result_indices=(0,),
        eligible_functions=("range_context",),
        required_functions=("range_context",),
    )
    result = _result(role_name="technical_analyst", tool_name="calc_price_range_position", fact_key="range_position_percent")
    validate_n4_role_evidence_basis_pointers(basis, tool_results=(result,))
    with pytest.raises(ValueError, match="different role"):
        validate_n4_role_evidence_basis_pointers(
            basis,
            tool_results=(_result(role_name="news_analyst", tool_name="calc_price_range_position", fact_key="range_position_percent"),),
        )
    with pytest.raises(ValueError, match="outside"):
        validate_n4_role_evidence_basis_pointers(basis, tool_results=())


def test_basis_schema_rejects_duplicate_pointers_and_functions() -> None:
    with pytest.raises(ValueError, match="pointers must be unique"):
        SavedN4RoleEvidenceBasisRead(
            role_name="technical_analyst",
            served_tool_result_indices=(0, 0),
            eligible_functions=(),
            required_functions=(),
        )
    with pytest.raises(ValueError, match="must be eligible"):
        SavedN4RoleEvidenceBasisRead(
            role_name="news_analyst",
            served_tool_result_indices=(),
            eligible_functions=(),
            required_functions=("record_absence",),
        )
    with pytest.raises(ValueError, match="eligible functions must be unique"):
        SavedN4RoleEvidenceBasisRead(
            role_name="technical_analyst",
            served_tool_result_indices=(),
            eligible_functions=("range_context", "range_context"),
            required_functions=(),
        )


def test_historical_role_finding_omits_basis_and_reader_api_has_no_basis_field() -> None:
    historical = SavedToolMediatedRoleFindingSetRead(
        role_name="technical_analyst",
        role_status="completed",
        findings=(),
        warning_codes=(),
    )
    assert historical.evidence_basis is None
    assert "evidence_basis" not in SavedAgentTeamSummaryApiRead.model_fields


def test_basis_role_and_function_vocabularies_are_self_consistent() -> None:
    basis = SavedN4RoleEvidenceBasisRead(
        role_name="technical_analyst",
        served_tool_result_indices=(),
        eligible_functions=("range_context",),
        required_functions=(),
    )
    with pytest.raises(ValueError, match="containing role"):
        SavedToolMediatedRoleFindingSetRead(
            role_name="news_analyst",
            role_status="completed",
            findings=(),
            warning_codes=(),
            evidence_basis=basis,
        )
    with pytest.raises(ValueError, match="not valid for its role"):
        SavedN4RoleEvidenceBasisRead(
            role_name="news_analyst",
            served_tool_result_indices=(),
            eligible_functions=("window_adequacy",),
            required_functions=(),
        )


def test_function_orders_are_closed_and_required_is_a_prefix_only_for_originating_build() -> None:
    assert P36_N4_ROLE_FUNCTION_ORDER["technical_analyst"] == (
        "window_adequacy", "recency_against_review", "dominant_limitation",
        "verification", "range_context", "volatility_context",
    )
    assert P36_N4_REQUIRED_FUNCTION_ORDER["technical_analyst"] == (
        "window_adequacy", "recency_against_review", "dominant_limitation", "verification",
    )
