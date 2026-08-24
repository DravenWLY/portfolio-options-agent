"""The backend-owned deterministic figures section.

Real numbers, reviewed labels, no model. This is the only surface some figures can
ever reach: after the offer-boundary ruling, private portfolio facts never go to an
external provider, so cash impact cannot arrive through an analyst note at any
point in the future. It appears here or nowhere.
"""

from __future__ import annotations

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration.deterministic_figures import (
    P36_DETERMINISTIC_FIGURES_EMPTY,
    P36_DETERMINISTIC_FIGURES_HEADING,
    P36_DETERMINISTIC_FIGURES_TABLE_HEADER,
    P36_DETERMINISTIC_FIGURE_TOOL_ORDER,
    p36_contributing_calculation_results,
    p36_deterministic_figure_rows,
    p36_deterministic_figures_section,
)
from app.services.agent_team.orchestration.calculation_prefix import build_p36_calculation_prefix
from app.services.agent_team.orchestration.deterministic_standalone import (
    _CALC_DISPLAY_LABELS,
    _CALC_REQUESTING_ROLE,
)
from app.services.agent_team.tools import ToolRequest, ToolResult, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)


def _all_calc_results(version: str = P36_CALC_TOOL_CONTRACT_VERSION_V2) -> tuple:
    evidence = foundation._public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    registry = default_tool_registry()
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=tool, requesting_role=_CALC_REQUESTING_ROLE.get(tool, "risk_management_agent")),
            evidence=evidence,
            registry=registry,
            contract_version=version,
        )
        for tool in P36_DETERMINISTIC_FIGURE_TOOL_ORDER
    )


def _full_calc_prefix() -> tuple[ToolResult, ...]:
    evidence = foundation._public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    return build_p36_calculation_prefix(evidence, registry=default_tool_registry())


def _synthetic_v2_result(
    *,
    tool_name: str,
    value_labels: tuple[dict[str, str], ...],
    role_name: str = "risk_management_agent",
    invocation_args: dict[str, str] | None = None,
) -> ToolResult:
    public = tool_name in {"calc_return_windows", "calc_macro_series_change"}
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,
        status="ok",
        evidence_tier="public" if public else "agent_safe",
        data_mode="public" if public else "agent_safe",
        source_key="frozen_saved_evidence_calculations",
        source_label="Frozen saved-evidence calculations",
        evidence_refs=("public_market_context",) if public else ("before_after_portfolio_impact",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("public_market_context",) if public else ("before_after_portfolio_impact",),
            "value_labels": value_labels,
            "method_label": "Synthetic frozen calculation",
            "as_of_labels": ("saved review time",),
            "caveats": (),
            "outcome": "available",
            "invocation_args": invocation_args or {},
        },
        provenance="frozen_saved_evidence",
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def _identical_macro_instance(*, discriminator: str, role_name: str = "technical_analyst") -> ToolResult:
    return _synthetic_v2_result(
        tool_name="calc_macro_series_change",
        role_name=role_name,
        value_labels=(
            {
                "fact_key": "macro_series_label",
                "slot_id": f"macro_series_label__{discriminator}",
                "value_label": "Consumer Price Index",
                "unit_label": "label",
            },
            {
                "fact_key": "macro_current_value",
                "slot_id": f"macro_current_value__{discriminator}",
                "value_label": "5 percent",
                "unit_label": "percent",
            },
        ),
    )


def test_the_section_renders_real_backend_owned_figures() -> None:
    section = p36_deterministic_figures_section(_all_calc_results())
    rows = [line for line in section if line.startswith("| ") and line != P36_DETERMINISTIC_FIGURES_TABLE_HEADER]

    assert section[0] == P36_DETERMINISTIC_FIGURES_HEADING
    assert P36_DETERMINISTIC_FIGURES_TABLE_HEADER in section
    assert len(rows) > 50, f"only {len(rows)} figures; the fixture no longer exercises the calculations"
    assert any(character.isdigit() for line in rows for character in line)


def test_full_calculation_prefix_observes_reviewed_figure_counts() -> None:
    results = _full_calc_prefix()
    rows = p36_deterministic_figure_rows(results)

    assert len(results) == 19
    # C11-C13 are source-rights-dormant V2 unavailable envelopes and therefore
    # contribute no value rows to the deterministic figures table.
    assert len(rows) == 74
    assert len(p36_contributing_calculation_results(results)) == 14
    assert any(row.startswith("| Event-window recency |") for row in rows)
    assert any(row.startswith("| Cash impact |") for row in rows)


def test_distinct_frozen_instances_with_identical_rendered_rows_both_survive() -> None:
    first = _identical_macro_instance(discriminator="cpi_a")
    second = _identical_macro_instance(discriminator="cpi_b")

    rows = p36_deterministic_figure_rows((first, second))

    assert rows.count("| Macro-series change | Latest reading (Consumer Price Index) | 5 percent |") == 2


def test_exact_duplicate_frozen_instance_renders_once() -> None:
    instance = _identical_macro_instance(discriminator="cpi_a")

    rows = p36_deterministic_figure_rows((instance, instance))

    assert rows.count("| Macro-series change | Latest reading (Consumer Price Index) | 5 percent |") == 1
    assert p36_contributing_calculation_results((instance, instance)) == (instance,)


def test_conflicting_frozen_instance_is_suppressed_regardless_of_input_order() -> None:
    first = _synthetic_v2_result(
        tool_name="calc_macro_series_change",
        role_name="technical_analyst",
        value_labels=(
            {
                "fact_key": "macro_current_value",
                "slot_id": "macro_current_value__cpi_a",
                "value_label": "5 percent",
                "unit_label": "percent",
            },
        ),
    )
    conflict = _synthetic_v2_result(
        tool_name="calc_macro_series_change",
        role_name="technical_analyst",
        value_labels=(
            {
                "fact_key": "macro_current_value",
                "slot_id": "macro_current_value__cpi_a",
                "value_label": "6 percent",
                "unit_label": "percent",
            },
        ),
    )

    expected = ()
    assert p36_deterministic_figure_rows((first, conflict)) == expected
    assert p36_deterministic_figure_rows((conflict, first)) == expected
    assert p36_contributing_calculation_results((first, conflict)) == ()
    assert p36_contributing_calculation_results((conflict, first)) == ()


def test_canonical_invocation_args_keep_identical_rows_distinct() -> None:
    value_labels = (
        {
            "fact_key": "bucket_label",
            "slot_id": "bucket_label",
            "value_label": "Stock / ETF",
            "unit_label": "label",
        },
    )
    industry = _synthetic_v2_result(
        tool_name="calc_exposure_delta",
        value_labels=value_labels,
        invocation_args={"scope_category": "industry"},
    )
    sector = _synthetic_v2_result(
        tool_name="calc_exposure_delta",
        value_labels=value_labels,
        invocation_args={"scope_category": "sector"},
    )

    rows = p36_deterministic_figure_rows((industry, sector))

    assert rows.count("| Exposure change | Exposure bucket | Stock / ETF |") == 2


def test_role_is_part_of_frozen_instance_identity() -> None:
    technical = _identical_macro_instance(discriminator="cpi_a", role_name="technical_analyst")
    risk = _identical_macro_instance(discriminator="cpi_a", role_name="risk_management_agent")

    rows = p36_deterministic_figure_rows((technical, risk))

    assert rows.count("| Macro-series change | Latest reading (Consumer Price Index) | 5 percent |") == 2


def test_frozen_instance_identity_never_reaches_markdown() -> None:
    rows = p36_deterministic_figure_rows(
        (
            _identical_macro_instance(discriminator="cpi_a"),
            _synthetic_v2_result(
                tool_name="calc_exposure_delta",
                value_labels=(
                    {
                        "fact_key": "bucket_label",
                        "slot_id": "bucket_label",
                        "value_label": "Stock / ETF",
                        "unit_label": "label",
                    },
                ),
                invocation_args={"scope_category": "sector"},
            ),
        )
    )
    markdown = "\n".join(rows)

    for token in (
        "technical_analyst",
        "risk_management_agent",
        "calc_macro_series_change",
        "calc_exposure_delta",
        "slot_id",
        "macro_current_value__cpi_a",
        "invocation_args",
        "scope_category",
        "sector",
    ):
        assert token not in markdown


def test_cash_impact_appears_here_because_it_can_appear_nowhere_else() -> None:
    """Private portfolio facts are never offered to a provider. This is the only
    surface that can ever show them to the reader.
    """

    rows = p36_deterministic_figure_rows(_all_calc_results())
    cash_rows = [row for row in rows if row.startswith(f"| {_CALC_DISPLAY_LABELS['calc_cash_impact']} |")]

    assert cash_rows, "cash impact is absent from the only surface that can carry it"
    assert len(cash_rows) == 4
    assert all(any(character.isdigit() for character in row) for row in cash_rows)


def test_v1_results_contribute_nothing_rather_than_rendering_unlabelled() -> None:
    """v1 strips slot_id, so a multi-instance fact cannot be told from its
    siblings. Feeding those rows to the instance labeller would EMPTY the table;
    printing them anyway would put a figure under a description that may belong to
    a different instance. Silence is correct; a mislabelled figure is not.
    """

    assert p36_deterministic_figure_rows(_all_calc_results(P36_CALC_TOOL_CONTRACT_VERSION_V1)) == ()

    section = p36_deterministic_figures_section(_all_calc_results(P36_CALC_TOOL_CONTRACT_VERSION_V1))
    assert P36_DETERMINISTIC_FIGURES_EMPTY in section
    # "not available" is not "evidence was absent" -- the evidence exists and
    # merely lacks the contract version this section requires.
    assert "absent" not in " ".join(section).lower()
    assert "no evidence" not in " ".join(section).lower()


@pytest.mark.parametrize(
    ("tool_name", "qualifier"),
    (
        ("calc_macro_series_change", "(Consumer Price Index)"),
        ("calc_event_window", "(8-K)"),
        ("calc_freshness_inventory", "(Public market context: Synthetic frozen end-of-day window)"),
    ),
)
def test_multi_instance_figures_carry_their_instance_qualifier(tool_name: str, qualifier: str) -> None:
    """The reader must be able to tell which series a number belongs to."""

    rows = p36_deterministic_figure_rows(_all_calc_results())
    tool_rows = [row for row in rows if row.startswith(f"| {_CALC_DISPLAY_LABELS[tool_name]} |")]

    assert tool_rows, f"{tool_name} produced no figures; the fixture no longer covers it"
    assert any(qualifier in row for row in tool_rows), f"{tool_name} figures are not instance-qualified"


def test_no_internal_identity_reaches_the_section() -> None:
    section = "\n".join(p36_deterministic_figures_section(_all_calc_results()))

    for token in ("slot_id", "carrier_ref", "evslot_", "invocation_args", "calculation_slot_ref", "__"):
        assert token not in section
    for tool_name in P36_DETERMINISTIC_FIGURE_TOOL_ORDER:
        assert tool_name not in section


def test_figures_follow_the_reviewed_calculation_order_and_never_repeat() -> None:
    rows = p36_deterministic_figure_rows(_all_calc_results())

    assert len(rows) == len(set(rows))
    seen_order: list[str] = []
    for row in rows:
        calculation = row.split(" | ")[0].removeprefix("| ")
        if calculation not in seen_order:
            seen_order.append(calculation)
    expected = [
        _CALC_DISPLAY_LABELS[tool]
        for tool in P36_DETERMINISTIC_FIGURE_TOOL_ORDER
        if _CALC_DISPLAY_LABELS[tool] in seen_order
    ]
    assert seen_order == expected


def test_the_section_names_no_model_and_claims_no_analysis() -> None:
    """Backend-composed. It must not read as an analyst having said anything."""

    section = " ".join(p36_deterministic_figures_section(_all_calc_results())).lower()

    assert "no analyst model produced or described them" in section
    for forbidden in ("recommend", "should buy", "should sell", "we expect", "our view"):
        assert forbidden not in section
