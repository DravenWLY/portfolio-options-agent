"""Pure construction and validation for the private N4 evidence basis.

ACTIVE. Lane B bound this to the request path: both P36 analyst loops call
build_n4_role_evidence_basis on every iteration, and the outcome decides whether
a role has anything to write. The module itself stays PURE -- it reads no runner
state, no route, no startup hook, no provider and no source module, and the exact
offered registry is always supplied by the originating run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas.reports import (
    N4RoleEvidenceFunction,
    P36MeasuredAnalystRole,
    SavedN4RoleEvidenceBasisRead,
    SavedToolMediatedToolResultRead,
)
from app.services.agent_team.dormant_rights import P36_DORMANT_RIGHTS_POLICY

P36_N4_BASIS_VERSION = "p36_n4_role_evidence_basis_v1"
P36_N4_ANALYST_ROLES: tuple[P36MeasuredAnalystRole, ...] = (
    "risk_management_agent",
    "technical_analyst",
    "fundamentals_analyst",
    "news_analyst",
)

# The order is a reviewed backend order. It is not the order of a model's
# response and is deliberately independent from the frozensets used by the
# auditor's historical validation helpers.
P36_N4_ROLE_FUNCTION_ORDER: dict[P36MeasuredAnalystRole, tuple[N4RoleEvidenceFunction, ...]] = {
    "risk_management_agent": (
        "scope_coverage",
        "input_vintage",
        "dominant_limitation",
        "verification",
        "structure_shape",
        "concentration_context",
    ),
    "technical_analyst": (
        "window_adequacy",
        "recency_against_review",
        "dominant_limitation",
        "verification",
        "range_context",
        "volatility_context",
    ),
    "fundamentals_analyst": (
        "record_coverage",
        "record_recency",
        "dominant_limitation",
        "verification",
        "profile_statement_relation",
    ),
    "news_analyst": (
        "record_composition",
        "record_absence",
        "dominant_limitation",
        "verification",
        "timing_against_review",
    ),
}
P36_N4_REQUIRED_FUNCTION_ORDER: dict[P36MeasuredAnalystRole, tuple[N4RoleEvidenceFunction, ...]] = {
    role: functions[:4] for role, functions in P36_N4_ROLE_FUNCTION_ORDER.items()
}


@dataclass(frozen=True)
class P36N4PublicCalculationInvocation:
    """One role-bound public calculation invocation in the reviewed manifest."""

    role_name: P36MeasuredAnalystRole
    calculation_id: Literal["C6", "C7", "C8", "C9", "C10", "C11", "C12", "C13", "C14", "C15"]
    tool_name: str


P36_N4_PUBLIC_CALCULATION_MANIFEST: tuple[P36N4PublicCalculationInvocation, ...] = (
    P36N4PublicCalculationInvocation("technical_analyst", "C6", "calc_price_range_position"),
    P36N4PublicCalculationInvocation("technical_analyst", "C7", "calc_return_windows"),
    P36N4PublicCalculationInvocation("technical_analyst", "C8", "calc_drawdown_stats"),
    P36N4PublicCalculationInvocation("technical_analyst", "C9", "calc_volatility_stats"),
    P36N4PublicCalculationInvocation("technical_analyst", "C10", "calc_ma_relationships"),
    P36N4PublicCalculationInvocation("fundamentals_analyst", "C11", "calc_financial_ratios"),
    P36N4PublicCalculationInvocation("fundamentals_analyst", "C12", "calc_period_change"),
    P36N4PublicCalculationInvocation("news_analyst", "C13", "calc_macro_series_change"),
    P36N4PublicCalculationInvocation("news_analyst", "C14", "calc_event_window"),
    P36N4PublicCalculationInvocation("technical_analyst", "C15", "calc_freshness_inventory"),
    P36N4PublicCalculationInvocation("fundamentals_analyst", "C15", "calc_freshness_inventory"),
    P36N4PublicCalculationInvocation("news_analyst", "C15", "calc_freshness_inventory"),
)
P36_N4_DORMANT_CALCULATION_TOOLS = frozenset(P36_DORMANT_RIGHTS_POLICY)

# One leading value row is the offerability anchor for each function. This is a
# copy of the reviewed binding table, kept here so the pure basis seam does not
# import the live runner. The exact final offered registry still comes from the
# originating run and is supplied to build_n4_role_evidence_basis.
_N4_FUNCTION_ANCHORS: dict[tuple[P36MeasuredAnalystRole, N4RoleEvidenceFunction], tuple[str, str]] = {
    ("risk_management_agent", "scope_coverage"): ("calc_exposure_delta", "bucket_label"),
    ("risk_management_agent", "input_vintage"): ("calc_freshness_inventory", "freshness_inventory_item"),
    ("risk_management_agent", "verification"): ("calc_cash_impact", "cash_after_value"),
    ("risk_management_agent", "dominant_limitation"): ("calc_concentration_metrics", "position_count"),
    ("risk_management_agent", "structure_shape"): ("calc_exposure_delta", "trade_delta_value"),
    ("risk_management_agent", "concentration_context"): ("calc_concentration_metrics", "largest_single_name_percent"),
    ("technical_analyst", "window_adequacy"): ("calc_return_windows", "return_one_week_percent"),
    ("technical_analyst", "recency_against_review"): ("calc_freshness_inventory", "freshness_inventory_item"),
    ("technical_analyst", "dominant_limitation"): ("calc_drawdown_stats", "maximum_drawdown_percent"),
    ("technical_analyst", "verification"): ("calc_ma_relationships", "close_vs_sma_fifty"),
    ("technical_analyst", "range_context"): ("calc_price_range_position", "range_position_percent"),
    ("technical_analyst", "volatility_context"): ("calc_volatility_stats", "annualized_volatility_percent"),
    ("fundamentals_analyst", "record_coverage"): ("calc_period_change", "statement_metric_label"),
    ("fundamentals_analyst", "record_recency"): ("calc_period_change", "statement_current_period"),
    ("fundamentals_analyst", "dominant_limitation"): ("calc_freshness_inventory", "dominant_limitation"),
    ("fundamentals_analyst", "verification"): ("calc_period_change", "statement_absolute_change"),
    ("fundamentals_analyst", "profile_statement_relation"): ("calc_financial_ratios", "gross_margin_percent"),
    ("news_analyst", "record_composition"): ("calc_event_window", "event_date"),
    ("news_analyst", "record_absence"): ("calc_macro_series_change", "macro_series_label"),
    ("news_analyst", "dominant_limitation"): ("calc_freshness_inventory", "dominant_limitation"),
    ("news_analyst", "verification"): ("calc_event_window", "event_date"),
    ("news_analyst", "timing_against_review"): ("calc_event_window", "event_timing_label"),
}


@dataclass(frozen=True)
class P36N4OfferedRegistryEntry:
    """One fact from the exact final, run-owned offered registry.

    The registry is deliberately fact-level. A function may have several offered
    facts, and one fact may be the reviewed leading anchor for more than one
    function. Function eligibility is derived from these exact fact identities
    and the static originating-run binding table below.
    """

    role_name: P36MeasuredAnalystRole
    tool_name: str
    tool_result_index: int
    fact_key: str
    slot_id: str


N4BasisOutcome = Literal["ready", "no_evidence", "conflict"]


@dataclass(frozen=True)
class P36N4RoleEvidenceBasisBuild:
    basis: SavedN4RoleEvidenceBasisRead | None
    outcome: N4BasisOutcome


def _static_error(message: str) -> ValueError:
    """Keep construction failures input-free and safe for future callers."""

    return ValueError(message)


def _value_rows(result: SavedToolMediatedToolResultRead) -> tuple[dict[str, object], ...]:
    rows = result.summary_payload.get("value_labels")
    if not isinstance(rows, (tuple, list)):
        return ()
    return tuple(row for row in rows if isinstance(row, dict))


def _has_exact_offered_fact(
    result: SavedToolMediatedToolResultRead,
    *,
    fact_key: str,
    slot_id: str,
) -> bool:
    return any(
        row.get("fact_key") == fact_key
        and row.get("slot_id") == slot_id
        and isinstance(row.get("value_label"), str)
        and bool(row.get("value_label", "").strip())
        for row in _value_rows(result)
    )


def _dated_reader_offerable(result: SavedToolMediatedToolResultRead) -> bool:
    if result.availability not in {"available", "limited"}:
        return False
    # The actual reader projection preserves ToolResult.as_of. A value row or
    # as_of_labels entry alone is not enough: otherwise C14 would be offered and
    # then disappear from the reader's dated table.
    return result.as_of is not None


def _invocation_identity(result: SavedToolMediatedToolResultRead) -> tuple[str, str, tuple[tuple[str, str], ...]]:
    raw = result.summary_payload.get("invocation_args")
    if not isinstance(raw, dict):
        return result.role_name, result.tool_name, ()
    return result.role_name, result.tool_name, tuple(sorted((str(key), str(value)) for key, value in raw.items()))


def _validate_dormant_conflicts(tool_results: tuple[SavedToolMediatedToolResultRead, ...]) -> None:
    states: dict[tuple[str, str, tuple[tuple[str, str], ...]], set[str]] = {}
    for result in tool_results:
        if result.tool_name not in P36_N4_DORMANT_CALCULATION_TOOLS:
            continue
        states.setdefault(_invocation_identity(result), set()).add(result.availability)
    for values in states.values():
        if "not_available" in values and values & {"available", "limited"}:
            raise _static_error("N4 evidence basis has a conflicting dormant calculation identity")
    if any(values & {"available", "limited"} for values in states.values()):
        raise _static_error("N4 source-rights-dormant calculation must remain unavailable")


def validate_n4_role_evidence_basis_pointers(
    basis: SavedN4RoleEvidenceBasisRead,
    *,
    tool_results: tuple[SavedToolMediatedToolResultRead, ...],
) -> None:
    """Validate only artifact-local pointer integrity for a frozen basis."""

    for index in basis.served_tool_result_indices:
        if index >= len(tool_results):
            raise _static_error("N4 evidence basis pointer is outside the frozen tool-result tuple")
        if tool_results[index].role_name != basis.role_name:
            raise _static_error("N4 evidence basis pointer belongs to a different role")


def build_n4_role_evidence_basis(
    *,
    role_name: P36MeasuredAnalystRole,
    offered_registry: tuple[P36N4OfferedRegistryEntry, ...],
    served_tool_result_indices: tuple[int, ...],
    tool_results: tuple[SavedToolMediatedToolResultRead, ...],
) -> P36N4RoleEvidenceBasisBuild:
    """Build the one authoritative basis from the final offered registry.

    This function never consults current role rules after producing the carrier;
    its role/function tables are only the originating-run declarations used to
    construct the ordered result. The frozen validator does not call this helper.
    """

    if role_name not in P36_N4_ANALYST_ROLES:
        raise _static_error("N4 evidence basis role is not an approved analyst role")
    if len(set(served_tool_result_indices)) != len(served_tool_result_indices):
        raise _static_error("N4 served tool-result indices must be unique")
    if any(index < 0 or index >= len(tool_results) for index in served_tool_result_indices):
        raise _static_error("N4 served tool-result index is outside the frozen tool-result tuple")
    if any(tool_results[index].role_name != role_name for index in served_tool_result_indices):
        raise _static_error("N4 served tool-result subset contains another role")

    _validate_dormant_conflicts(tool_results)
    served = set(served_tool_result_indices)
    offered_facts: set[tuple[str, int, str, str]] = set()
    for entry in offered_registry:
        if entry.role_name != role_name:
            raise _static_error("N4 offered registry contains an invalid role entry")
        if entry.tool_result_index not in served or entry.tool_result_index >= len(tool_results):
            raise _static_error("N4 offered registry points outside the served role-result subset")
        if not isinstance(entry.fact_key, str) or not entry.fact_key or not isinstance(entry.slot_id, str) or not entry.slot_id:
            raise _static_error("N4 offered registry fact identity is malformed")
        result = tool_results[entry.tool_result_index]
        if entry.tool_name != result.tool_name:
            raise _static_error("N4 offered registry tool does not match its result")
        if result.contract_version != "p36_calc_envelope_v2":
            raise _static_error("N4 offered registry contains a non-v2 calculation result")
        if not _has_exact_offered_fact(result, fact_key=entry.fact_key, slot_id=entry.slot_id):
            raise _static_error("N4 offered registry fact is absent from its frozen result")
        offered_facts.add((entry.tool_name, entry.tool_result_index, entry.fact_key, entry.slot_id))

    eligible: list[N4RoleEvidenceFunction] = []
    for function in P36_N4_ROLE_FUNCTION_ORDER[role_name]:
        tool_name, anchor = _N4_FUNCTION_ANCHORS[(role_name, function)]
        if tool_name in P36_N4_DORMANT_CALCULATION_TOOLS:
            continue
        matching_facts = (
            (result_index, slot_id)
            for offered_tool, result_index, fact_key, slot_id in offered_facts
            if offered_tool == tool_name and fact_key == anchor
        )
        if any(
            _dated_reader_offerable(tool_results[result_index])
            for result_index, _slot_id in matching_facts
        ):
            eligible.append(function)

    required = tuple(function for function in P36_N4_REQUIRED_FUNCTION_ORDER[role_name] if function in eligible)
    basis = SavedN4RoleEvidenceBasisRead(
        role_name=role_name,
        served_tool_result_indices=served_tool_result_indices,
        eligible_functions=tuple(eligible),
        required_functions=required,
    )
    if not eligible or not required:
        return P36N4RoleEvidenceBasisBuild(basis=basis, outcome="no_evidence")
    return P36N4RoleEvidenceBasisBuild(basis=basis, outcome="ready")


__all__ = [
    "P36_N4_ANALYST_ROLES",
    "P36_N4_BASIS_VERSION",
    "P36_N4_DORMANT_CALCULATION_TOOLS",
    "P36_N4_PUBLIC_CALCULATION_MANIFEST",
    "P36_N4_REQUIRED_FUNCTION_ORDER",
    "P36_N4_ROLE_FUNCTION_ORDER",
    "P36N4OfferedRegistryEntry",
    "P36N4PublicCalculationInvocation",
    "P36N4RoleEvidenceBasisBuild",
    "build_n4_role_evidence_basis",
    "validate_n4_role_evidence_basis_pointers",
]
