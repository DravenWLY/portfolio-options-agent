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
    p36_deterministic_figure_rows,
    p36_deterministic_figures_section,
)
from app.services.agent_team.orchestration.deterministic_standalone import (
    _CALC_DISPLAY_LABELS,
    _CALC_REQUESTING_ROLE,
)
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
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


def test_the_section_renders_real_backend_owned_figures() -> None:
    section = p36_deterministic_figures_section(_all_calc_results())
    rows = [line for line in section if line.startswith("| ") and line != P36_DETERMINISTIC_FIGURES_TABLE_HEADER]

    assert section[0] == P36_DETERMINISTIC_FIGURES_HEADING
    assert P36_DETERMINISTIC_FIGURES_TABLE_HEADER in section
    assert len(rows) > 50, f"only {len(rows)} figures; the fixture no longer exercises the calculations"
    assert any(character.isdigit() for line in rows for character in line)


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
