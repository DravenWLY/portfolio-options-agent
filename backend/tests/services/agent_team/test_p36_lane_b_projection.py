"""Lane B: v2 fact-label projection, slot-preserving dedup, invocation-args
resolution, opaque model-facing references, and the v1 precondition.

Consumes the authoritative definitions from envelopes.py. No parallel slot
catalogue or shared fixture is created here.
"""

import pytest

from app.services.agent_team.auditing.live_report_gates import prompt_fact_labels_for_tool_result
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import ToolResult
from app.services.agent_team.tools.envelopes import (
    P36_CALC_EVENT_SLOT_SUFFIX_RE,
    P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS,
    P36_CALC_REVIEWED_ARG_KEYS,
    P36_CALC_SLOT_FACT_KEYS,
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)

_PUBLIC_CALC_TOOLS = frozenset(
    {
        "calc_price_range_position", "calc_return_windows", "calc_drawdown_stats", "calc_volatility_stats",
        "calc_ma_relationships", "calc_financial_ratios", "calc_period_change", "calc_macro_series_change",
        "calc_event_window", "calc_freshness_inventory",
    }
)
EVENT_ALIAS_A = "evslot_" + "a" * 32
EVENT_ALIAS_B = "evslot_" + "b" * 32


def _calc_result(
    *,
    tool_name: str,
    role_name: str,
    rows: tuple[dict[str, str], ...],
    version: str,
    invocation_args: dict[str, str] | None = None,
) -> ToolResult:
    payload: dict[str, object] = {
        "calc_name": tool_name,
        "inputs_used": ("synthetic_reviewed_record",),
        "value_labels": rows,
        "method_label": "Synthetic Lane B calculation",
        "as_of_labels": ("saved review time",),
        "caveats": (),
        "outcome": "available",
    }
    if version == P36_CALC_TOOL_CONTRACT_VERSION_V2:
        payload["invocation_args"] = dict(invocation_args or {})
    # The reviewed tier follows the TOOL, not the role.
    tier = "public" if tool_name in _PUBLIC_CALC_TOOLS else "agent_safe"
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,  # type: ignore[arg-type]
        status="ok",
        evidence_tier=tier,
        data_mode=tier,
        source_label="Synthetic reviewed record",
        availability="available",
        evidence_refs=("synthetic_reviewed_record",),
        summary_payload=payload,
        is_mock=True,
        contract_version=version,
    )


def _row(fact_key: str, value_label: str, slot_id: str | None = None) -> dict[str, str]:
    row = {"fact_key": fact_key, "value_label": value_label, "unit_label": "label"}
    if slot_id is not None:
        row["slot_id"] = slot_id
    return row


def test_v2_projection_preserves_slot_id() -> None:
    result = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="news_analyst",
        rows=(
            _row("freshness_inventory_item", "Section A: not reviewed", "freshness_inventory_item__section_a"),
            _row("freshness_inventory_item", "Section B: not reviewed", "freshness_inventory_item__section_b"),
        ),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    projected = prompt_fact_labels_for_tool_result(result)
    slots = [row.get("slot_id") for row in projected if row["fact_key"] == "freshness_inventory_item"]
    assert slots == ["freshness_inventory_item__section_a", "freshness_inventory_item__section_b"]


def test_distinct_slots_with_identical_fact_key_and_value_both_survive() -> None:
    """The failure the v1 dedup hid: two multi-instance facts with the same
    rendered value collapsed to one and an instance was lost silently.
    """

    identical = "Section: not reviewed"
    result = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="news_analyst",
        rows=(
            _row("freshness_inventory_item", identical, "freshness_inventory_item__section_a"),
            _row("freshness_inventory_item", identical, "freshness_inventory_item__section_b"),
        ),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    projected = [row for row in prompt_fact_labels_for_tool_result(result) if row["fact_key"] == "freshness_inventory_item"]

    assert len(projected) == 2
    assert {row["slot_id"] for row in projected} == {
        "freshness_inventory_item__section_a",
        "freshness_inventory_item__section_b",
    }
    assert {row["value_label"] for row in projected} == {identical}


def test_v1_projection_is_unchanged_and_carries_no_slot_id() -> None:
    """Historical readback stays byte-stable: same collapse, no new key."""

    identical = "Section: not reviewed"
    result = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="news_analyst",
        rows=(_row("freshness_inventory_item", identical), _row("freshness_inventory_item", identical)),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V1,
    )
    projected = [row for row in prompt_fact_labels_for_tool_result(result) if row["fact_key"] == "freshness_inventory_item"]

    assert len(projected) == 1
    assert all("slot_id" not in row for row in projected)


def test_resolution_never_shadows_a_different_argument_set() -> None:
    """First-match on tool_name alone returns whichever invocation landed first,
    so a binding pinned to one dimension could render another's values.
    """

    industry = _calc_result(
        tool_name="calc_exposure_delta",
        role_name="risk_management_agent",
        rows=(_row("bucket_label", "Industry bucket", "bucket_label"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        invocation_args={"scope_category": "industry"},
    )
    single_name = _calc_result(
        tool_name="calc_exposure_delta",
        role_name="risk_management_agent",
        rows=(_row("bucket_label", "Single-name bucket", "bucket_label"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        invocation_args={"scope_category": "single_name"},
    )
    # single_name deliberately first, so a first-match resolver would return it.
    role_results = (single_name, industry)

    resolved = runner.n4_resolve_calculation_result(
        "risk_management_agent", "calc_exposure_delta", (("scope_category", "industry"),), role_results
    )
    assert resolved is industry

    resolved_other = runner.n4_resolve_calculation_result(
        "risk_management_agent", "calc_exposure_delta", (("scope_category", "single_name"),), role_results
    )
    assert resolved_other is single_name


def test_exact_duplicate_invocations_are_interchangeable() -> None:
    args = {"scope_category": "industry"}
    first = _calc_result(
        tool_name="calc_exposure_delta",
        role_name="risk_management_agent",
        rows=(_row("bucket_label", "Industry bucket", "bucket_label"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        invocation_args=args,
    )
    second = _calc_result(
        tool_name="calc_exposure_delta",
        role_name="risk_management_agent",
        rows=(_row("bucket_label", "Industry bucket", "bucket_label"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        invocation_args=args,
    )
    resolved = runner.n4_resolve_calculation_result(
        "risk_management_agent", "calc_exposure_delta", (("scope_category", "industry"),), (first, second)
    )
    assert resolved in (first, second)


def test_resolution_does_not_cross_roles() -> None:
    other_role = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="technical_analyst",
        rows=(_row("freshness_inventory_item", "Section A", "freshness_inventory_item__section_a"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    assert runner.n4_resolve_calculation_result(
        "news_analyst", "calc_freshness_inventory", (), (other_role,)
    ) is None


def test_v1_result_fails_closed_before_dispatch() -> None:
    """No model call, no fact references, and no evidence-absence prose: the
    evidence may exist and merely lack slot identity.
    """

    v1 = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="news_analyst",
        rows=(_row("freshness_inventory_item", "Section A"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V1,
    )
    v2 = _calc_result(
        tool_name="calc_freshness_inventory",
        role_name="news_analyst",
        rows=(_row("freshness_inventory_item", "Section A", "freshness_inventory_item__section_a"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )

    code = runner.n4_track3_v1_precondition((v1,))
    assert code == runner._N4_FACT_CONTRACT_WITHHELD_CODE
    assert "absent" not in code and "unavailable_evidence" not in code
    assert runner.n4_track3_v1_precondition((v2,)) is None


def test_event_carrier_alias_is_never_model_facing() -> None:
    """The frozen normalized carrier alias identifies the event inside the
    artifact. Projection produces a separate opaque reference so the alias never
    reaches a model payload, reader, API, diagnostic, warning, or log.
    """

    result = _calc_result(
        tool_name="calc_event_window",
        role_name="news_analyst",
        rows=(
            _row("event_date", "2026-05-29", f"event_date__{EVENT_ALIAS_B}"),
            _row("event_date", "2026-05-30", f"event_date__{EVENT_ALIAS_A}"),
        ),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    refs = runner.n4_model_facing_fact_refs(result)

    assert set(refs) == {f"event_date__{EVENT_ALIAS_A}", f"event_date__{EVENT_ALIAS_B}"}
    for internal, model_facing in refs.items():
        assert P36_CALC_EVENT_SLOT_SUFFIX_RE.search(model_facing) is None
        assert "evslot_" not in model_facing
    # Deterministic and content-derived, not emission order.
    assert refs[f"event_date__{EVENT_ALIAS_A}"] == "event_date__e1"
    assert refs[f"event_date__{EVENT_ALIAS_B}"] == "event_date__e2"


def test_non_event_slots_keep_their_readable_reference() -> None:
    result = _calc_result(
        tool_name="calc_macro_series_change",
        role_name="news_analyst",
        rows=(_row("macro_series_label", "Consumer Price Index", "macro_series_label__cpi"),),
        version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    refs = runner.n4_model_facing_fact_refs(result)
    assert refs == {"macro_series_label__cpi": "macro_series_label__cpi"}


def test_lane_b_consumes_the_authoritative_definitions() -> None:
    """No parallel slot catalogue: the runner reads envelopes.py, never a copy."""

    assert "freshness_inventory_item" in P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS["calc_freshness_inventory"]
    assert "bucket_label" in P36_CALC_SLOT_FACT_KEYS["calc_exposure_delta"]
    assert P36_CALC_REVIEWED_ARG_KEYS["calc_exposure_delta"] == frozenset({"scope_category"})
    runner_source = runner.__file__
    with open(runner_source, encoding="utf-8") as handle:
        source = handle.read()
    assert "P36_CALC_SLOT_FACT_KEYS: dict" not in source
    assert "P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS: dict" not in source
