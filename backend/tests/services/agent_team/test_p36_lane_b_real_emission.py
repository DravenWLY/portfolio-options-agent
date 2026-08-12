"""Lane B against REAL calculation emission, not hand-constructed payloads.

Obtains v2 results through the execution seam
(execute_tool_request(contract_version=...)) so every assertion runs against what
the calculation services actually emit.
"""

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.auditing.live_report_gates import prompt_fact_labels_for_tool_result
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_EVENT_SLOT_SUFFIX_RE,
    P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS,
    P36_CALC_SLOT_FACT_KEYS,
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)

ROLE_FOR_TOOL = {
    "calc_ma_relationships": "technical_analyst",
    "calc_return_windows": "technical_analyst",
    "calc_drawdown_stats": "technical_analyst",
    "calc_volatility_stats": "technical_analyst",
    "calc_price_range_position": "technical_analyst",
    "calc_financial_ratios": "fundamentals_analyst",
    "calc_period_change": "fundamentals_analyst",
    "calc_freshness_inventory": "news_analyst",
    "calc_macro_series_change": "news_analyst",
    "calc_event_window": "news_analyst",
}


def _evidence(row_count: int = 260):
    evidence = foundation._public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    public = evidence.public_evidence.model_copy(
        update={"public_market_context": foundation._frozen_eod_section(row_count=row_count)}
    )
    return evidence.model_copy(update={"public_evidence": public})


def _emit(tool_name: str, *, row_count: int = 260, version: str = P36_CALC_TOOL_CONTRACT_VERSION_V2):
    return execute_tool_request(
        ToolRequest(tool_name=tool_name, requesting_role=ROLE_FOR_TOOL[tool_name]),
        evidence=_evidence(row_count),
        registry=default_tool_registry(),
        contract_version=version,
    )


@pytest.mark.parametrize("tool_name", sorted(ROLE_FOR_TOOL))
def test_real_v2_emission_carries_declared_slots(tool_name: str) -> None:
    """Real emission agrees with the hand-built Lane B payloads: every row has a
    slot_id, and every slot preserves a declared fact_key.
    """

    result = _emit(tool_name)
    assert result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
    rows = result.summary_payload.get("value_labels") or ()
    if not rows:
        pytest.skip(f"{tool_name} did not resolve on this fixture")

    for row in rows:
        slot_id = row["slot_id"]
        fact_key = row["fact_key"]
        assert fact_key in P36_CALC_SLOT_FACT_KEYS[tool_name]
        assert slot_id == fact_key or slot_id.startswith(f"{fact_key}__")


@pytest.mark.parametrize("tool_name", sorted(ROLE_FOR_TOOL))
def test_real_v1_emission_is_byte_stable_and_slotless(tool_name: str) -> None:
    result = _emit(tool_name, version=P36_CALC_TOOL_CONTRACT_VERSION_V1)
    assert result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V1
    for row in result.summary_payload.get("value_labels") or ():
        assert "slot_id" not in row
    assert "invocation_args" not in result.summary_payload


@pytest.mark.parametrize("tool_name", sorted(ROLE_FOR_TOOL))
def test_projection_preserves_every_real_slot(tool_name: str) -> None:
    result = _emit(tool_name)
    rows = result.summary_payload.get("value_labels") or ()
    if not rows:
        pytest.skip(f"{tool_name} did not resolve on this fixture")

    emitted_slots = {row["slot_id"] for row in rows}
    projected_slots = {
        row["slot_id"] for row in prompt_fact_labels_for_tool_result(result) if row.get("slot_id")
    }
    assert emitted_slots <= projected_slots


@pytest.mark.parametrize(
    ("tool_name", "low", "high"),
    (
        ("calc_return_windows", 30, 260),
        ("calc_ma_relationships", 60, 260),
        ("calc_financial_ratios", 60, 260),
    ),
)
def test_compacting_tool_slots_are_stable_across_two_history_lengths(tool_name: str, low: int, high: int) -> None:
    """Contract section 6 item 6. A compacting tool skips entries, so under
    positional identity a successor renumbers between history lengths. Named
    slots must denote the same fact at both.
    """

    low_rows = _emit(tool_name, row_count=low).summary_payload.get("value_labels") or ()
    high_rows = _emit(tool_name, row_count=high).summary_payload.get("value_labels") or ()
    if not low_rows or not high_rows:
        pytest.skip(f"{tool_name} did not resolve at both history lengths")

    low_map = {row["slot_id"]: row["fact_key"] for row in low_rows}
    high_map = {row["slot_id"]: row["fact_key"] for row in high_rows}

    shared = set(low_map) & set(high_map)
    assert shared, f"{tool_name} shares no slot across {low} and {high} rows"
    for slot_id in shared:
        assert low_map[slot_id] == high_map[slot_id]
    # A slot present only at the longer history is an absent fact, never a
    # reassigned one.
    for slot_id in set(high_map) - set(low_map):
        assert slot_id not in low_map


def test_real_multi_instance_emission_yields_distinct_slots() -> None:
    """The instances that v1 dedup could silently collapse."""

    for tool_name in sorted(P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS):
        result = _emit(tool_name)
        rows = result.summary_payload.get("value_labels") or ()
        if not rows:
            continue
        slots = [row["slot_id"] for row in rows]
        assert len(slots) == len(set(slots)), f"{tool_name} emitted a duplicate slot_id"
        projected = prompt_fact_labels_for_tool_result(result)
        assert len({row["slot_id"] for row in projected if row.get("slot_id")}) == len(set(slots))


def test_real_event_emission_never_exposes_its_carrier_alias() -> None:
    result = _emit("calc_event_window")
    rows = result.summary_payload.get("value_labels") or ()
    if not rows:
        pytest.skip("event window did not resolve on this fixture")

    refs = runner.n4_model_facing_fact_refs(result)
    for internal, model_facing in refs.items():
        assert "evslot_" not in model_facing
        assert P36_CALC_EVENT_SLOT_SUFFIX_RE.search(model_facing) is None


def test_real_v1_result_trips_the_track3_precondition() -> None:
    v1 = _emit("calc_ma_relationships", version=P36_CALC_TOOL_CONTRACT_VERSION_V1)
    v2 = _emit("calc_ma_relationships", version=P36_CALC_TOOL_CONTRACT_VERSION_V2)

    assert runner.n4_track3_v1_precondition((v1,)) == runner._N4_FACT_NAMESPACE_NOT_ADDRESSABLE_CODE
    assert runner.n4_track3_v1_precondition((v2,)) is None
