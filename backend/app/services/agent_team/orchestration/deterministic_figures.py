"""Backend-owned deterministic figures section: real numbers, reviewed labels.

No model involvement, no prompt, no calibration. Every value here is a frozen
calculation output and every description is a reviewed backend-owned display
label, so nothing in this section can be mislabelled by a model that guessed.

This is the only place some figures can ever appear. Private portfolio facts --
cash impact above all -- are never offered to an external provider, so they cannot
reach the reader through an analyst note at any point in the future. They reach
the reader here or not at all.

CONTRACT VERSION MATTERS HERE. Multi-instance facts are separated only by the
slot_id discriminator, which the v1 envelope strips. Feeding v1 rows to the
instance labeller would return nothing and EMPTY the table rather than label it,
so this module composes from v2 results and refuses v1 rather than silently
rendering less. deterministic_standalone.py, which still runs at v1, is a separate
surface and is deliberately untouched.
"""

from __future__ import annotations

from app.services.agent_team.orchestration.deterministic_standalone import (
    _CALC_DISPLAY_LABELS,
    _CALC_REQUESTING_ROLE,
    _CALC_TOOL_NAMES,
)
from app.services.agent_team.tools import ToolResult
from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSION_V2
from app.services.reports.display_labels import p36_instance_display_labels

P36_DETERMINISTIC_FIGURES_HEADING = "## Calculated figures"
P36_DETERMINISTIC_FIGURES_TABLE_HEADER = "| Calculation | Figure | Value |"
P36_DETERMINISTIC_FIGURES_TABLE_RULE = "| --- | --- | ---: |"
# Contract section 7, exact. Reader-facing text here must not say "backend",
# "reviewed" or "verified": each implies a person checked these figures, and
# nobody did -- the system fixed them, which is a different and stronger claim.
P36_DETERMINISTIC_FIGURES_NOTE = (
    "Every figure below was calculated from the evidence frozen for this review. "
    "Both the value and its description are fixed by the system; no analyst model "
    "produced or described them."
)
P36_DETERMINISTIC_FIGURES_EMPTY = (
    "No calculated figures were available from the evidence frozen for this review."
)
# Reviewed calculation display order. Taken from the standalone module rather than
# retyped so the two surfaces cannot drift into naming the same calculation
# differently for the same reader.
P36_DETERMINISTIC_FIGURE_TOOL_ORDER = (*_CALC_TOOL_NAMES, "calc_freshness_inventory")


def p36_deterministic_figure_rows(results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    """Render one table row per reviewed figure, in reviewed calculation order.

    A v1 result contributes nothing: without slot_id there is no instance identity,
    so a multi-instance fact cannot be told from its siblings and a row would be
    printed under a description that might belong to a different instance. Silence
    is correct there; a mislabelled figure is not.
    """

    by_tool: dict[str, list[ToolResult]] = {}
    for result in results:
        if result.tool_name.startswith("calc_") and result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2:
            by_tool.setdefault(result.tool_name, []).append(result)

    rows: list[str] = []
    seen: set[str] = set()
    for tool_name in P36_DETERMINISTIC_FIGURE_TOOL_ORDER:
        calculation_label = _CALC_DISPLAY_LABELS.get(tool_name)
        if calculation_label is None:
            continue
        for result in by_tool.get(tool_name, ()):
            payload_rows = result.summary_payload.get("value_labels")
            if not isinstance(payload_rows, (tuple, list)):
                continue
            labels = p36_instance_display_labels(tool_name, payload_rows)
            for row in payload_rows:
                if not isinstance(row, dict):
                    continue
                slot_id = row.get("slot_id")
                value = row.get("value_label")
                if not isinstance(slot_id, str) or not isinstance(value, str) or not value.strip():
                    continue
                label = labels.get(slot_id)
                # No reviewed label, or a multi-instance group with no descriptor:
                # the figure is real but the backend cannot say what it is, so it
                # is omitted rather than described by guess.
                if not label:
                    continue
                rendered = f"| {calculation_label} | {label} | {value} |"
                if rendered in seen:
                    continue
                seen.add(rendered)
                rows.append(rendered)
    return tuple(rows)


def p36_deterministic_figures_section(results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    """The complete section, or an honest empty statement.

    The empty statement says no figure was AVAILABLE. It does not say the evidence
    was absent, because the evidence may exist and merely lack the contract version
    this section requires -- claiming absence would be untrue about the source.
    """

    rows = p36_deterministic_figure_rows(results)
    if not rows:
        # Contract section 7: when no row is available the COMPLETE section is
        # exactly these two lines. No trailing blank, no explanatory addition.
        return (P36_DETERMINISTIC_FIGURES_HEADING, P36_DETERMINISTIC_FIGURES_EMPTY)
    return (
        P36_DETERMINISTIC_FIGURES_HEADING,
        P36_DETERMINISTIC_FIGURES_NOTE,
        "",
        P36_DETERMINISTIC_FIGURES_TABLE_HEADER,
        P36_DETERMINISTIC_FIGURES_TABLE_RULE,
        *rows,
    )


def p36_deterministic_figures_markdown(results: tuple[ToolResult, ...]) -> tuple[str, int]:
    """The frozen section markdown and its row count, composed once.

    Both are FROZEN VALUES, not a read-time view. A label corrected after a report
    is saved applies to future reports only; a historical report keeps the words it
    was saved with, because a reader returning to a saved review must see what they
    saw, not what the current code would say now.
    """

    rows = p36_deterministic_figure_rows(results)
    section = p36_deterministic_figures_section(results)
    return "\n".join(section), len(rows)


def p36_contributing_calculation_results(results: tuple[ToolResult, ...]) -> tuple[ToolResult, ...]:
    """The v2 calculation results that actually contributed at least one row."""

    contributing: list[ToolResult] = []
    for result in results:
        if result.tool_name.startswith("calc_") and result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2:
            if p36_deterministic_figure_rows((result,)):
                contributing.append(result)
    return tuple(contributing)
