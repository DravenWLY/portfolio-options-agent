"""Deterministic rendering of frozen fundamentals period metadata.

This module only formats the N3-D1 fields already frozen with normalized
statement facts.  It never acquires data, parses display labels, or invokes a
calculation tool during rendering.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from app.schemas.reports import SavedPublicEvidenceFactRead, SavedPublicEvidenceSectionRead
from app.services.agent_team.tools.envelopes import ToolResult


_WITHHELD_LINE = (
    "Company statement facts were not reviewed: the reporting period for the saved figures "
    "could not be established from the saved evidence."
)
_FLOW_LENGTH_UNAVAILABLE_LINE = (
    "Some flow statement figures were not reviewed: the reporting period length could not be established."
)
_CHANGE_UNAVAILABLE_LINE = (
    "Period-over-period change was not computed: no comparable prior period of the same length was established."
)
_FILING_GAP_LINE = "Filing dates were not disclosed for one or more periods."
_RETRIEVAL_GAP_LINE = "Retrieval time was not disclosed in the saved evidence."

_GROUP_ORDER = {"income_statement": 0, "cash_flow": 1, "balance_sheet": 2}
_GROUP_LABELS = {
    "income_statement": "Income statement",
    "cash_flow": "Cash flow statement",
    "balance_sheet": "Balance sheet",
}
_PERIOD_TYPE_ORDER = {"annual": 0, "ttm": 1, "quarter": 2, None: 3, "other": 4}


def compose_fundamentals_period_floor(
    section: SavedPublicEvidenceSectionRead,
    *,
    frozen_period_change: ToolResult | None = None,
) -> str:
    """Render N3-D2 Company context from a frozen section and frozen C12 result."""

    if (
        "fundamentals_period_end_not_established" in section.caveat_codes
        or not section.facts
        or not any(fact.statement_period is not None for fact in section.facts)
    ):
        return _WITHHELD_LINE

    facts = tuple(fact for fact in section.facts if fact.statement_period is not None)
    visible = tuple(
        fact
        for fact in facts
        if fact.statement_period is not None and fact.statement_period.period_type != "other"
    )
    if not visible:
        return _WITHHELD_LINE

    lines: list[str] = ["#### Company context"]
    facts_by_end: dict[date, list[SavedPublicEvidenceFactRead]] = defaultdict(list)
    for fact in visible:
        assert fact.statement_period is not None
        facts_by_end[fact.statement_period.fiscal_period_end].append(fact)

    change = _frozen_change_row(facts, frozen_period_change)
    newest_end = max(facts_by_end)
    for period_end in sorted(facts_by_end, reverse=True):
        lines.extend(("", f"##### Reporting period ended {_long_date(period_end)}"))
        grouped: dict[tuple[str, str, str | None], list[SavedPublicEvidenceFactRead]] = defaultdict(list)
        for fact in facts_by_end[period_end]:
            assert fact.statement_period is not None
            period = fact.statement_period
            grouped[(period.statement_group, period.measure_kind, period.period_type)].append(fact)
        for group_key in sorted(
            grouped,
            key=lambda key: (_GROUP_ORDER[key[0]], _PERIOD_TYPE_ORDER[key[2]]),
        ):
            group, measure_kind, period_type = group_key
            lines.extend(
                (
                    _subheading(group, measure_kind, period_type, period_end),
                    "| Statement item | Value |",
                    "| --- | --- |",
                )
            )
            lines.extend(
                f"| {fact.fact_label} | {fact.value_label or 'Value was not disclosed'} |"
                for fact in grouped[group_key]
            )
        if change is not None and change.current_period_end == period_end:
            lines.append(change.line)
        elif frozen_period_change is not None and period_end == newest_end and _c12_refused(frozen_period_change):
            lines.append(_CHANGE_UNAVAILABLE_LINE)

    has_retained_other = any(
        fact.statement_period is not None
        and fact.statement_period.measure_kind == "flow"
        and fact.statement_period.period_type == "other"
        for fact in facts
    )
    has_missing_flow_length = "fundamentals_period_length_not_established" in section.caveat_codes
    if has_retained_other or has_missing_flow_length:
        lines.append(_FLOW_LENGTH_UNAVAILABLE_LINE)

    lines.extend(("", "##### What was verified", _provenance_line(section, facts)))
    return "\n".join(lines)


def _subheading(group: str, measure_kind: str, period_type: str | None, period_end: date) -> str:
    label = _GROUP_LABELS[group]
    if measure_kind == "stock":
        return f"{label} — as of {_long_date(period_end)}"
    phrases = {
        "quarter": "for the three months ended",
        "annual": "for the fiscal year ended",
        "ttm": "for the trailing twelve months ended",
    }
    return f"{label} — {phrases[period_type]} {_long_date(period_end)}"


def _provenance_line(
    section: SavedPublicEvidenceSectionRead,
    facts: tuple[SavedPublicEvidenceFactRead, ...],
) -> str:
    by_end: dict[date, list[SavedPublicEvidenceFactRead]] = defaultdict(list)
    for fact in facts:
        assert fact.statement_period is not None
        by_end[fact.statement_period.fiscal_period_end].append(fact)
    period_clauses: list[str] = []
    filing_gap = False
    for period_end in sorted(by_end, reverse=True):
        period_facts = by_end[period_end]
        clause = _provenance_period_clause(period_end, period_facts)
        filing_dates = {
            fact.statement_period.filing_date
            for fact in period_facts
            if fact.statement_period is not None
        }
        if len(filing_dates) == 1 and None not in filing_dates:
            filing_date = next(iter(filing_dates))
            assert filing_date is not None
            clause += f", from a filing dated {_long_date(filing_date)}"
        else:
            filing_gap = True
        period_clauses.append(clause)

    first, *remaining = period_clauses
    text = f"Company statement facts: newest period covered is {first}"
    for clause in remaining:
        text += f"; additional figures cover {clause}"
    text += "."
    if filing_gap:
        text += f" {_FILING_GAP_LINE}"
    if section.collected_at is None:
        return text + f" {_RETRIEVAL_GAP_LINE}"
    timezone = section.collected_at.tzname() or "UTC"
    return (
        text
        + f" Retrieved from {section.source_label} on {_long_date(section.collected_at.date())} ({timezone})."
        + " Filings published after that retrieval are not included."
    )


def _provenance_period_clause(period_end: date, facts: list[SavedPublicEvidenceFactRead]) -> str:
    flow_types = {
        fact.statement_period.period_type
        for fact in facts
        if fact.statement_period is not None and fact.statement_period.measure_kind == "flow"
    }
    if len(flow_types) == 1:
        period_type = next(iter(flow_types))
        phrases = {
            "quarter": "the quarter ended",
            "annual": "the fiscal year ended",
            "ttm": "the trailing twelve months ended",
        }
        if period_type in phrases:
            return f"{phrases[period_type]} {_long_date(period_end)}"
    return f"the reporting period ended {_long_date(period_end)}"


class _FrozenChangeRow:
    def __init__(self, *, current_period_end: date, line: str) -> None:
        self.current_period_end = current_period_end
        self.line = line


def _frozen_change_row(
    facts: tuple[SavedPublicEvidenceFactRead, ...],
    result: ToolResult | None,
) -> _FrozenChangeRow | None:
    if result is None or result.tool_name != "calc_period_change" or result.role_name != "fundamentals_analyst":
        return None
    payload = result.summary_payload
    if payload.get("outcome") != "available":
        return None
    labels = {
        str(item.get("fact_key")): str(item.get("value_label"))
        for item in payload.get("value_labels", ())
        if isinstance(item, dict) and isinstance(item.get("fact_key"), str) and isinstance(item.get("value_label"), str)
    }
    metric = labels.get("statement_metric_label")
    change = labels.get("statement_percent_change")
    current_marker = labels.get("statement_current_period")
    prior_marker = labels.get("statement_prior_period")
    if not all((metric, change, current_marker, prior_marker)):
        return None
    current = next(
        (
            fact
            for fact in facts
            if fact.fact_label == metric
            and fact.statement_period is not None
            and _c12_period_marker(fact.statement_period.fiscal_period_end, fact.statement_period.period_type) == current_marker
        ),
        None,
    )
    prior = next(
        (
            fact
            for fact in facts
            if fact.fact_label == metric
            and fact.statement_period is not None
            and _c12_period_marker(fact.statement_period.fiscal_period_end, fact.statement_period.period_type) == prior_marker
        ),
        None,
    )
    if current is None or prior is None or current.statement_period is None or prior.statement_period is None:
        return None
    if current.statement_period.period_type != prior.statement_period.period_type:
        return None
    current_phrase = _comparison_period_phrase(current.statement_period.period_type, current.statement_period.fiscal_period_end)
    prior_phrase = _comparison_period_phrase(prior.statement_period.period_type, prior.statement_period.fiscal_period_end)
    if current_phrase is None or prior_phrase is None:
        return None
    return _FrozenChangeRow(
        current_period_end=current.statement_period.fiscal_period_end,
        line=f"{metric} change vs {prior_phrase}: {change} ({current_phrase}).",
    )


def _c12_refused(result: ToolResult) -> bool:
    return (
        result.tool_name == "calc_period_change"
        and result.role_name == "fundamentals_analyst"
        and result.summary_payload.get("outcome") != "available"
    )


def _c12_period_marker(period_end: date, period_type: str | None) -> str:
    return (
        f"Fiscal period end: {period_end.isoformat()}; period type: {period_type}"
        if period_type is not None
        else f"Fiscal period end: {period_end.isoformat()}"
    )


def _comparison_period_phrase(period_type: str | None, period_end: date) -> str | None:
    phrases = {
        "quarter": "the quarter ended",
        "annual": "the fiscal year ended",
        "ttm": "the trailing twelve months ended",
    }
    if period_type not in phrases:
        return None
    return f"{phrases[period_type]} {_long_date(period_end)}"


def _long_date(value: date) -> str:
    return value.strftime("%B %d, %Y").replace(" 0", " ")
