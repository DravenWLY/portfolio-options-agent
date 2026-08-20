"""P36 deterministic calculation tools over frozen saved evidence only.

These tools deliberately consume the saved display sections rather than current
account state.  They expose only derived labels, method/as-of labels, caveats,
and frozen evidence references through the P36 calculation-envelope contract.
"""

from __future__ import annotations

from typing import get_args

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import re

from app.schemas.reports import (
    POLICY_SCOPE_NOT_REVIEWED_CAVEAT,
    SavedEvidencePackageRead,
    SavedEvidenceSectionRead,
    SavedPublicEvidenceFactRead,
    SavedPublicEvidenceSectionRead,
)
from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
    ToolRegistryEntry,
    ToolRequest,
    ToolResult,
)
from app.services.market_data.quote_freeze import compare_frozen_quote_to_eod


P36_CALC_SOURCE_KEY = "frozen_saved_evidence_calculations"
P36_CALC_SOURCE_LABEL = "Frozen saved-evidence calculations"
_EXPOSURE_TABLE_HEADER = ": Row | Before $ | Before % | Trade Delta $ | After $ | After %."
_OPTION_FLOWS = frozenset({"covered_call", "cash_secured_put"})
_PUBLIC_CALC_TOOL_NAMES = frozenset(
    {
        "calc_price_range_position",
        "calc_return_windows",
        "calc_drawdown_stats",
        "calc_volatility_stats",
        "calc_ma_relationships",
        "calc_financial_ratios",
        "calc_period_change",
        "calc_macro_series_change",
        "calc_event_window",
        "calc_freshness_inventory",
    }
)
_PUBLIC_TECHNICAL_CALC_NAMES = frozenset(
    {
        "calc_price_range_position",
        "calc_return_windows",
        "calc_drawdown_stats",
        "calc_volatility_stats",
        "calc_ma_relationships",
    }
)
_FUNDAMENTALS_RATIOS = (
    ("income_statement_gross_profit", "income_statement_revenue", "gross_margin_percent", "percent"),
    ("income_statement_operating_income", "income_statement_revenue", "operating_margin_percent", "percent"),
    ("income_statement_net_income", "income_statement_revenue", "net_margin_percent", "percent"),
    ("cash_flow_free_cash_flow", "income_statement_revenue", "free_cash_flow_margin_percent", "percent"),
    ("balance_sheet_current_assets", "balance_sheet_current_liabilities", "current_ratio", "ratio"),
)
_PUBLIC_FRESHNESS_SECTION_BY_ROLE: dict[str, tuple[str, ...]] = {
    "technical_analyst": (
        "public_technical_context",
        "public_market_context",
        "market_quote_freshness",
    ),
    "fundamentals_analyst": (
        "public_company_profile",
        "public_fundamentals_snapshot",
        "public_events_calendar",
    ),
    "news_analyst": (
        "public_news_snapshot",
        "public_events_calendar",
        "public_market_context",
        "economic_awareness_snapshot",
        "market_mood_snapshot",
        "fred_macro_series_snapshot",
    ),
    # Portfolio and risk roles can receive agent-safe content elsewhere, but
    # this public calculation deliberately inventories only public lanes.
    "risk_management_agent": (
        "public_market_context",
        "market_quote_freshness",
    ),
    "portfolio_manager_agent": (
        "public_company_profile",
        "public_fundamentals_snapshot",
        "public_news_snapshot",
        "public_events_calendar",
        "public_technical_context",
        "public_market_context",
        "economic_awareness_snapshot",
        "market_mood_snapshot",
        "fred_macro_series_snapshot",
    ),
}
_DOMINANT_LIMITATION_MATERIALITY_BY_ROLE: dict[str, tuple[str, ...]] = {
    "technical_analyst": (
        "public_market_context",
        "public_technical_context",
        "market_quote_freshness",
        # Closed-vocabulary coverage, appended AFTER the reviewed order so no
        # existing ranking priority moves. A position here is consulted only for
        # a section this role can actually rank.
        "fred_macro_series_snapshot",
        "public_company_profile",
        "public_events_calendar",
        "public_fundamentals_snapshot",
        "public_news_snapshot",
    ),
    "fundamentals_analyst": (
        "public_fundamentals_snapshot",
        "public_company_profile",
        "public_events_calendar",
        # Closed-vocabulary coverage, appended AFTER the reviewed order so no
        # existing ranking priority moves. A position here is consulted only for
        # a section this role can actually rank.
        "fred_macro_series_snapshot",
        "public_market_context",
        "public_news_snapshot",
        "public_technical_context",
    ),
    "news_analyst": (
        "public_events_calendar",
        "fred_macro_series_snapshot",
        "economic_awareness_snapshot",
        "public_market_context",
        # Closed-vocabulary coverage, appended AFTER the reviewed order so no
        # existing ranking priority moves. A position here is consulted only for
        # a section this role can actually rank.
        "public_company_profile",
        "public_fundamentals_snapshot",
        "public_news_snapshot",
        "public_technical_context",
    ),
    "risk_management_agent": (
        "public_market_context",
        "market_quote_freshness",
        # Closed-vocabulary coverage, appended AFTER the reviewed order so no
        # existing ranking priority moves. A position here is consulted only for
        # a section this role can actually rank.
        "fred_macro_series_snapshot",
        "public_company_profile",
        "public_events_calendar",
        "public_fundamentals_snapshot",
        "public_news_snapshot",
        "public_technical_context",
    ),
}


def _validate_dominant_limitation_materiality_coverage() -> None:
    """Every role's materiality order must cover the CLOSED public vocabulary.

    The config half of this defect must not reach runtime. A gap
    against a closed literal is a static omission, so it is caught at import rather
    than discovered when a report is being frozen. Over-covering a key a role can
    never rank is harmless -- it only ever contributes an ordering position that is
    never consulted -- and it removes the judgement call entirely.

    Runtime withholding then fires only for genuinely OPEN private section keys,
    where section_key is a plain string and an unknown value is structurally
    possible. Same shape as the N4 evidence-binding validator.
    """

    from app.schemas.reports import SavedPublicEvidenceSectionKey

    closed_public_keys = frozenset(get_args(SavedPublicEvidenceSectionKey))
    uncovered = {
        role_name: sorted(closed_public_keys.difference(materiality))
        for role_name, materiality in _DOMINANT_LIMITATION_MATERIALITY_BY_ROLE.items()
        if closed_public_keys.difference(materiality)
    }
    if uncovered:
        raise ValueError(
            "dominant-limitation materiality order must cover the closed public evidence vocabulary: "
            + "; ".join(f"{role}: {', '.join(keys)}" for role, keys in sorted(uncovered.items()))
        )


_validate_dominant_limitation_materiality_coverage()

_FRESHNESS_SEVERITY_ORDER = {
    "error": 0,
    "unavailable": 1,
    "manual": 2,
    "unknown": 3,
    "stale": 4,
    "delayed": 5,
    "eod_only": 6,
}


@dataclass(frozen=True)
class _ExposureRow:
    label: str
    before_value: Decimal
    before_percent: Decimal
    trade_delta: Decimal
    after_value: Decimal
    after_percent: Decimal


@dataclass(frozen=True)
class _FrozenEodBar:
    bar_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None
    completion_status: str = "unknown"
    currency: str | None = None
    price_basis: str | None = None


def execute_calculation_tool(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    """Execute an approved P36 calculation from one frozen evidence package."""

    builders = {
        "calc_exposure_delta": _calc_exposure_delta,
        "calc_concentration_metrics": _calc_concentration_metrics,
        "calc_cash_impact": _calc_cash_impact,
        "calc_option_structure": _calc_option_structure,
        "calc_scenario_exposure": _calc_scenario_exposure,
        "calc_price_range_position": _calc_price_range_position,
        "calc_return_windows": _calc_return_windows,
        "calc_drawdown_stats": _calc_drawdown_stats,
        "calc_volatility_stats": _calc_volatility_stats,
        "calc_ma_relationships": _calc_ma_relationships,
        "calc_financial_ratios": _calc_financial_ratios,
        "calc_period_change": _calc_period_change,
        "calc_macro_series_change": _calc_macro_series_change,
        "calc_event_window": _calc_event_window,
        "calc_freshness_inventory": _calc_freshness_inventory,
    }
    return builders[entry.tool_name](request=request, evidence=evidence, entry=entry)


def _calc_exposure_delta(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    dimension, requested_bucket = _dimension_and_bucket(request.args.get("scope_category"))
    rows = _table_rows(evidence.before_after_portfolio_impact, dimension)
    if not rows:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("before_after_portfolio_impact",),
            caveats=("exposure_calculation_not_available",),
            method_label="Frozen before-and-after exposure table parser",
        )
    row = _select_bucket(rows, requested_bucket)
    if row is None:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("before_after_portfolio_impact",),
            caveats=("requested_exposure_bucket_not_available",),
            method_label="Frozen before-and-after exposure table parser",
        )
    value_labels = [
        _value("bucket_label", row.label, "label"),
        _value("before_value", _dollars(row.before_value), "dollars"),
        _value("before_percent", _percent(row.before_percent), "percent"),
        _value("trade_delta_value", _dollars(row.trade_delta), "dollars"),
        _value("after_value", _dollars(row.after_value), "dollars"),
        _value("after_percent", _percent(row.after_percent), "percent"),
    ]
    classified_coverage_percent = evidence.before_after_portfolio_impact.classified_coverage_percent
    if classified_coverage_percent is not None:
        value_labels.append(
            _value("classified_coverage_percent", _percent(classified_coverage_percent), "percent")
        )
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("before_after_portfolio_impact",),
        method_label="Frozen before-and-after exposure table parser",
        value_labels=tuple(value_labels),
    )


def _calc_concentration_metrics(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    rows = tuple(row for row in _table_rows(evidence.before_after_portfolio_impact, "single_name") if row.label != "Cash")
    if not rows:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("before_after_portfolio_impact", "concentration_risk_drift"),
            caveats=("concentration_calculation_not_available",),
            method_label="Frozen single-name concentration parser",
        )
    ranked = tuple(sorted(rows, key=lambda item: item.after_value, reverse=True))
    top_three_percent = sum((row.after_percent for row in ranked[:3]), Decimal("0"))
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("before_after_portfolio_impact", "concentration_risk_drift"),
        method_label="Frozen single-name concentration parser",
        value_labels=(
            _value("largest_single_name_percent", _percent(ranked[0].after_percent), "percent"),
            _value("largest_single_name_value", _dollars(ranked[0].after_value), "dollars"),
            _value("top_three_percent", _percent(top_three_percent), "percent"),
            _value("position_count", str(len(rows)), "count"),
        ),
    )


def _calc_cash_impact(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    cash = next((row for row in _table_rows(evidence.before_after_portfolio_impact, "single_name") if row.label == "Cash"), None)
    if cash is None:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("before_after_portfolio_impact", "liquidity_collateral_caveats"),
            caveats=("cash_impact_calculation_not_available",),
            method_label="Frozen cash-row impact parser",
        )
    consumption = _percent(abs(cash.trade_delta) / cash.before_value * Decimal("100")) if cash.before_value else "not_available"
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("before_after_portfolio_impact", "liquidity_collateral_caveats"),
        method_label="Frozen cash-row impact parser",
        value_labels=(
            _value("cash_before_value", _dollars(cash.before_value), "dollars"),
            _value("cash_after_value", _dollars(cash.after_value), "dollars"),
            _value("trade_cash_delta_value", _dollars(cash.trade_delta), "dollars"),
            _value("cash_consumption_percent", consumption, "percent"),
        ),
        caveats=("cash_impact_uses_saved_snapshot",),
    )


def _calc_option_structure(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    if evidence.trade_intent_summary.supported_flow not in _OPTION_FLOWS:
        return _not_applicable_result(
            request=request,
            entry=entry,
            evidence_refs=("trade_intent_summary",),
            caveats=("options_not_applicable",),
            method_label="Frozen options structure prerequisites check",
        )
    return _unable_result(
        request=request,
        entry=entry,
        evidence_refs=("trade_intent_summary", "options_exposure_summary", "liquidity_collateral_caveats"),
        caveats=(
            "pending_order_awareness_not_reviewed",
            "available_covered_shares_not_reviewed",
            "collateral_prerequisites_not_reviewed",
            "option_structure_not_fully_modelled",
        ),
        method_label="Frozen options structure prerequisites check",
    )


def _calc_scenario_exposure(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    if evidence.trade_intent_summary.supported_flow not in _OPTION_FLOWS:
        return _not_applicable_result(
            request=request,
            entry=entry,
            evidence_refs=("trade_intent_summary",),
            caveats=("options_not_applicable",),
            method_label="Frozen option assignment and call-away scenario prerequisites check",
        )
    return _unable_result(
        request=request,
        entry=entry,
        evidence_refs=("trade_intent_summary", "options_exposure_summary", "liquidity_collateral_caveats"),
        caveats=(
            "pending_order_awareness_not_reviewed",
            "available_covered_shares_not_reviewed",
            "assignment_callaway_scenarios_not_fully_modelled",
        ),
        method_label="Frozen option assignment and call-away scenario prerequisites check",
    )


def _calc_price_range_position(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    bars, section = _frozen_eod_bars(evidence)
    if len(bars) < 252:
        return _unable_market_history_result(
            request=request,
            entry=entry,
            section=section,
            method_label="Frozen end-of-day range-position calculation",
        )
    window = bars[-252:]
    high = max(bar.high for bar in window)
    low = min(bar.low for bar in window)
    close = window[-1].close
    position = Decimal("0") if high == low else (close - low) / (high - low) * Decimal("100")
    return _available_market_history_result(
        request=request,
        entry=entry,
        section=section,
        method_label="Frozen end-of-day range-position calculation",
        bars=window,
        value_labels=(
            _value("range_latest_close", _price(close), "price"),
            _value("range_high", _price(high), "price"),
            _value("range_low", _price(low), "price"),
            _value("range_position_percent", _percent(position), "percent"),
            _value("range_window_start_date", window[0].bar_date.isoformat(), "date"),
            _value("range_window_end_date", window[-1].bar_date.isoformat(), "date"),
        ),
    )


def _calc_return_windows(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    bars, section = _frozen_eod_bars(evidence)
    windows = (
        (5, "return_one_week_percent"),
        (21, "return_one_month_percent"),
        (63, "return_three_month_percent"),
        (126, "return_six_month_percent"),
        (252, "return_one_year_percent"),
    )
    values: list[dict[str, str]] = []
    for days, fact_key in windows:
        if len(bars) <= days:
            continue
        prior = bars[-(days + 1)].close
        if prior == 0:
            continue
        result = (bars[-1].close - prior) / prior * Decimal("100")
        values.append(_value(fact_key, _percent(result), "percent"))
    if not values:
        return _unable_market_history_result(
            request=request,
            entry=entry,
            section=section,
            method_label="Frozen end-of-day return-window calculation",
        )
    caveats = ("insufficient_history",) if len(values) != len(windows) else ()
    return _available_market_history_result(
        request=request,
        entry=entry,
        section=section,
        method_label="Frozen end-of-day return-window calculation",
        bars=bars,
        value_labels=tuple(values),
        extra_caveats=caveats,
    )


def _calc_drawdown_stats(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    bars, section = _frozen_eod_bars(evidence)
    if len(bars) < 2:
        return _unable_market_history_result(
            request=request,
            entry=entry,
            section=section,
            method_label="Frozen end-of-day drawdown calculation",
        )
    peak = bars[0].close
    peak_date = bars[0].bar_date
    worst_drawdown = Decimal("0")
    worst_peak_date = peak_date
    trough_date = bars[0].bar_date
    for bar in bars:
        if bar.close > peak:
            peak = bar.close
            peak_date = bar.bar_date
        if peak > 0:
            drawdown = (bar.close - peak) / peak * Decimal("100")
            if drawdown < worst_drawdown:
                worst_drawdown = drawdown
                worst_peak_date = peak_date
                trough_date = bar.bar_date
    return _available_market_history_result(
        request=request,
        entry=entry,
        section=section,
        method_label="Frozen end-of-day drawdown calculation",
        bars=bars,
        value_labels=(
            _value("maximum_drawdown_percent", _percent(worst_drawdown), "percent"),
            _value("drawdown_peak_date", worst_peak_date.isoformat(), "date"),
            _value("drawdown_trough_date", trough_date.isoformat(), "date"),
        ),
    )


def _calc_volatility_stats(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    bars, section = _frozen_eod_bars(evidence)
    returns = tuple(
        (current.close - prior.close) / prior.close
        for prior, current in zip(bars, bars[1:], strict=False)
        if prior.close != 0
    )
    if len(returns) < 21:
        return _unable_market_history_result(
            request=request,
            entry=entry,
            section=section,
            method_label="Frozen end-of-day annualized volatility calculation",
        )
    mean = sum(returns, Decimal("0")) / Decimal(len(returns))
    variance = sum((item - mean) ** 2 for item in returns) / Decimal(len(returns))
    annualized = variance.sqrt() * Decimal("252").sqrt() * Decimal("100")
    return _available_market_history_result(
        request=request,
        entry=entry,
        section=section,
        method_label="Frozen end-of-day annualized volatility calculation",
        bars=bars,
        value_labels=(
            _value("annualized_volatility_percent", _percent(annualized), "percent"),
            _value("volatility_return_count", str(len(returns)), "count"),
        ),
    )


def _calc_ma_relationships(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    bars, section = _frozen_eod_bars(evidence)
    closes = tuple(bar.close for bar in bars)
    if len(closes) < 50:
        return _unable_market_history_result(
            request=request,
            entry=entry,
            section=section,
            method_label="Frozen end-of-day moving-average relationship calculation",
        )
    latest = closes[-1]
    values = [
        _value("sma_fifty", _price(sum(closes[-50:]) / Decimal("50")), "price"),
    ]
    sma_fifty = sum(closes[-50:]) / Decimal("50")
    values.append(_value("close_vs_sma_fifty", _relationship(latest, sma_fifty), "category"))
    caveats: tuple[str, ...] = ()
    if len(closes) >= 200:
        sma_two_hundred = sum(closes[-200:]) / Decimal("200")
        values.extend(
            (
                _value("sma_two_hundred", _price(sma_two_hundred), "price"),
                _value("close_vs_sma_two_hundred", _relationship(latest, sma_two_hundred), "category"),
            )
        )
    else:
        caveats = ("insufficient_history",)
    quote = evidence.current_quote
    if quote is not None:
        quote_relationship = compare_frozen_quote_to_eod(
            quote,
            eod_price=latest,
            eod_currency=bars[-1].currency,
            eod_price_basis=bars[-1].price_basis,
            eod_date=bars[-1].bar_date,
        )
        if quote_relationship is not None:
            values.append(_value("quote_vs_latest_completed_close", quote_relationship, "relationship"))
    return _available_market_history_result(
        request=request,
        entry=entry,
        section=section,
        method_label="Frozen end-of-day moving-average relationship calculation",
        bars=bars,
        value_labels=tuple(values),
        extra_caveats=caveats,
    )


def _calc_financial_ratios(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    section = _public_section(evidence, "public_fundamentals_snapshot")
    if section is None or section.availability not in {"available", "limited"}:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="public_fundamentals_snapshot",
            section=section,
            unavailable_caveat="source_rights_not_approved",
            method_label="Frozen reported-statement ratio calculation",
        )

    facts = _latest_facts_by_key(section.facts)
    values: list[dict[str, str]] = []
    as_of_labels: list[str] = []
    for numerator_key, denominator_key, output_key, unit in _FUNDAMENTALS_RATIOS:
        numerator = _fact_decimal(facts.get(numerator_key))
        denominator = _fact_decimal(facts.get(denominator_key))
        if numerator is None or denominator in {None, Decimal("0")}:
            continue
        ratio = numerator / denominator
        rendered = _percent(ratio * Decimal("100")) if unit == "percent" else _ratio(ratio)
        values.append(_value(output_key, rendered, unit))
        as_of_labels.extend(_fact_as_of_labels(facts.get(numerator_key), facts.get(denominator_key)))
    if not values:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("public_fundamentals_snapshot",),
            caveats=tuple(dict.fromkeys((*section.caveat_codes, "required_statement_facts_not_available"))),
            method_label="Frozen reported-statement ratio calculation",
        )
    values.append(_value("computed_ratio_count", str(len(values)), "count"))
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("public_fundamentals_snapshot",),
        method_label="Frozen reported-statement ratio calculation",
        value_labels=tuple(values),
        caveats=section.caveat_codes,
        as_of_labels=tuple(dict.fromkeys(as_of_labels)) or ("saved review time",),
    )


def _calc_period_change(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    section = _public_section(evidence, "public_fundamentals_snapshot")
    if section is None or section.availability not in {"available", "limited"}:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="public_fundamentals_snapshot",
            section=section,
            unavailable_caveat="source_rights_not_approved",
            method_label="Frozen reported-statement period comparison",
        )
    pair = _statement_comparison_pair(section.facts)
    if pair is None:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="public_fundamentals_snapshot",
            section=section,
            unavailable_caveat="period_comparison_not_available",
            method_label="Frozen reported-statement period comparison",
        )
    current, prior = pair
    current_period = current.statement_period
    prior_period = prior.statement_period
    if current_period is None or prior_period is None:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="public_fundamentals_snapshot",
            section=section,
            unavailable_caveat="period_comparison_not_available",
            method_label="Frozen reported-statement period comparison",
        )
    current_value = _fact_decimal(current)
    prior_value = _fact_decimal(prior)
    if current_value is None or prior_value in {None, Decimal("0")}:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="public_fundamentals_snapshot",
            section=section,
            unavailable_caveat="period_comparison_not_available",
            method_label="Frozen reported-statement period comparison",
        )
    change = current_value - prior_value
    percent_change = change / abs(prior_value) * Decimal("100")
    unit = _fact_unit(current) or "reported units"
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("public_fundamentals_snapshot",),
        method_label="Frozen reported-statement period comparison",
        value_labels=(
            _value("statement_metric_label", current.fact_label, "label"),
            _value("statement_current_value", _number_with_unit(current_value, unit), unit),
            _value("statement_prior_value", _number_with_unit(prior_value, unit), unit),
            _value("statement_absolute_change", _number_with_unit(change, unit), unit),
            _value("statement_percent_change", _percent(percent_change), "percent"),
            _value("statement_change_direction", _direction(change), "direction"),
            _value("statement_current_period", _statement_period_label(current_period), "period"),
            _value("statement_prior_period", _statement_period_label(prior_period), "period"),
        ),
        caveats=section.caveat_codes,
        as_of_labels=(_statement_period_label(current_period), _statement_period_label(prior_period)),
    )


def _calc_macro_series_change(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    section = _public_section(evidence, "fred_macro_series_snapshot")
    if section is None or section.availability not in {"available", "limited"}:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="fred_macro_series_snapshot",
            section=section,
            unavailable_caveat="source_rights_not_approved",
            method_label="Frozen macro-series comparison",
        )
    values: list[dict[str, str]] = []
    as_of_labels: list[str] = []
    for current, prior in _macro_comparison_pairs(section.facts):
        series_slot_suffix = current.fact_key
        current_value = _fact_decimal(current)
        prior_value = _fact_decimal(prior)
        if current_value is None or prior_value is None:
            continue
        change = current_value - prior_value
        unit = _fact_unit(current) or "reported units"
        values.extend(
            (
                _value(
                    "macro_series_label",
                    current.fact_label,
                    "label",
                    slot_id=_instance_slot_id("macro_series_label", series_slot_suffix),
                ),
                _value(
                    "macro_current_value",
                    _number_with_unit(current_value, unit),
                    unit,
                    slot_id=_instance_slot_id("macro_current_value", series_slot_suffix),
                ),
                _value(
                    "macro_prior_value",
                    _number_with_unit(prior_value, unit),
                    unit,
                    slot_id=_instance_slot_id("macro_prior_value", series_slot_suffix),
                ),
                _value(
                    "macro_absolute_change",
                    _number_with_unit(change, unit),
                    unit,
                    slot_id=_instance_slot_id("macro_absolute_change", series_slot_suffix),
                ),
                _value(
                    "macro_change_direction",
                    _direction(change),
                    "direction",
                    slot_id=_instance_slot_id("macro_change_direction", series_slot_suffix),
                ),
                _value(
                    "macro_current_observation",
                    current.as_of_label or "saved current observation",
                    "period",
                    slot_id=_instance_slot_id("macro_current_observation", series_slot_suffix),
                ),
                _value(
                    "macro_prior_observation",
                    prior.as_of_label or "saved prior observation",
                    "period",
                    slot_id=_instance_slot_id("macro_prior_observation", series_slot_suffix),
                ),
            )
        )
        as_of_labels.extend(_fact_as_of_labels(current, prior))
    if not values:
        return _public_snapshot_unavailable_result(
            request=request,
            entry=entry,
            evidence_ref="fred_macro_series_snapshot",
            section=section,
            unavailable_caveat="macro_series_history_not_available",
            method_label="Frozen macro-series comparison",
        )
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("fred_macro_series_snapshot",),
        method_label="Frozen macro-series comparison",
        value_labels=tuple(values),
        caveats=section.caveat_codes,
        as_of_labels=tuple(dict.fromkeys(as_of_labels)),
    )


def _frozen_eod_bars(
    evidence: SavedEvidencePackageRead,
) -> tuple[tuple[_FrozenEodBar, ...], SavedPublicEvidenceSectionRead | None]:
    section = _public_section(evidence, "public_market_context")
    if section is None or section.availability not in {"available", "limited"}:
        return (), section
    if section.source_key != "fmp_eod_history":
        return (), section
    bars: list[_FrozenEodBar] = []
    for fact in section.facts:
        if fact.fact_key != "eod_ohlcv_bar" or not fact.value_label:
            continue
        parsed = _parse_frozen_eod_bar(fact.value_label, fact=fact)
        if parsed is not None:
            bars.append(parsed)
    deduped = {bar.bar_date: bar for bar in bars if bar.completion_status == "completed_session"}
    return tuple(deduped[key] for key in sorted(deduped)), section


def _parse_frozen_eod_bar(value: str, *, fact: SavedPublicEvidenceFactRead | None = None) -> _FrozenEodBar | None:
    parts = value.split("|")
    if len(parts) not in {6, 7}:
        return None
    try:
        parsed = _FrozenEodBar(
            bar_date=date.fromisoformat(parts[0]),
            open=Decimal(parts[1]),
            high=Decimal(parts[2]),
            low=Decimal(parts[3]),
            close=Decimal(parts[4]),
            volume=int(parts[5]) if parts[5] else None,
            completion_status=parts[6] if len(parts) == 7 else "unknown",
            currency=fact.currency if fact is not None else None,
            price_basis=fact.price_basis if fact is not None else None,
        )
    except (InvalidOperation, ValueError):
        return None
    if parsed.completion_status != "completed_session":
        return None
    return parsed


def _frozen_observation_as_of(observation_date: date) -> datetime:
    """Widen a frozen observation DATE to the datetime the result field carries.

    The evidence is a date -- an end-of-day session, a filing date. ToolResult.as_of
    is typed datetime, so the date must be widened to be carried at all. Midnight
    UTC is that widening, not a claim that anything was observed at midnight.

    Five consumers narrow it straight back: tool_mediated_runner :2936, :3102,
    :3120, :3780 and live_report_gates :216 all call .date() before rendering, so
    the time component is never read and never shown.

    The two FREEZE sites do not -- _frozen_tool_result and the standalone
    _frozen_result carry the raw datetime into an immutable record, where a later
    reader cannot tell a widened date from an observed time. That is why the
    widening is pinned by a test rather than left as a convention: a genuine
    timestamp reaching a calculation as_of fails there instead of being frozen.

    Nothing here reads a clock. The input is a date already frozen in the saved
    package, and a calculation that has no such date receives no as_of at all
    rather than a manufactured one.
    """

    return datetime.combine(observation_date, time.min, tzinfo=UTC)


def _unable_market_history_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    section: SavedPublicEvidenceSectionRead | None,
    method_label: str,
) -> ToolResult:
    caveats = list(section.caveat_codes) if section is not None else []
    caveats.extend(("frozen_eod_history_not_available", "insufficient_history"))
    return _unable_result(
        request=request,
        entry=entry,
        evidence_refs=("public_market_context",),
        caveats=tuple(dict.fromkeys(caveats)),
        method_label=method_label,
        as_of_labels=("saved review time", "window: frozen end-of-day history unavailable or too short"),
    )


def _available_market_history_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    section: SavedPublicEvidenceSectionRead | None,
    method_label: str,
    bars: tuple[_FrozenEodBar, ...],
    value_labels: tuple[dict[str, str], ...],
    extra_caveats: tuple[str, ...] = (),
) -> ToolResult:
    caveats = tuple(dict.fromkeys((*(section.caveat_codes if section is not None else ()), *extra_caveats)))
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("public_market_context",),
        method_label=method_label,
        value_labels=value_labels,
        caveats=caveats,
        as_of_labels=(
            f"Window: {bars[0].bar_date.isoformat()} to {bars[-1].bar_date.isoformat()}",
            f"As of: {bars[-1].bar_date.isoformat()}",
        ),
        # The LAST BAR the calculation used, not the section's own as_of. A section
        # collected after the final session would attribute these figures to a day
        # they were not observed on, and the figures are what the row is
        # attributing. This date is already the second as_of_label; it now also
        # survives to the reader.
        as_of=_frozen_observation_as_of(bars[-1].bar_date),
    )


def _relationship(value: Decimal, average: Decimal) -> str:
    if value > average:
        return "above"
    if value < average:
        return "below"
    return "equal"


def _price(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN):f} per share"


def _latest_facts_by_key(
    facts: tuple[SavedPublicEvidenceFactRead, ...],
) -> dict[str, SavedPublicEvidenceFactRead]:
    latest: dict[str, SavedPublicEvidenceFactRead] = {}
    for fact in facts:
        current = latest.get(fact.fact_key)
        if current is None or _fact_period_date(fact) > _fact_period_date(current):
            latest[fact.fact_key] = fact
    return latest


def _statement_comparison_pair(
    facts: tuple[SavedPublicEvidenceFactRead, ...],
) -> tuple[SavedPublicEvidenceFactRead, SavedPublicEvidenceFactRead] | None:
    grouped: dict[str, list[SavedPublicEvidenceFactRead]] = {}
    for fact in facts:
        period = fact.statement_period
        if period is None or period.measure_kind != "flow" or period.period_type in {None, "other"}:
            continue
        grouped.setdefault(fact.fact_key, []).append(fact)
    ordered_keys = ("income_statement_revenue", *sorted(key for key in grouped if key != "income_statement_revenue"))
    for key in ordered_keys:
        candidates = sorted(
            grouped.get(key, ()),
            key=lambda fact: fact.statement_period.fiscal_period_end if fact.statement_period is not None else date.min,
            reverse=True,
        )
        if len(candidates) < 2:
            continue
        current = candidates[0]
        comparable_key = current.statement_period.period_type if current.statement_period is not None else None
        prior = next(
            (
                candidate
                for candidate in candidates[1:]
                if candidate.statement_period is not None and candidate.statement_period.period_type == comparable_key
            ),
            None,
        )
        if prior is not None:
            return current, prior
    return None


def _macro_comparison_pairs(
    facts: tuple[SavedPublicEvidenceFactRead, ...],
) -> tuple[tuple[SavedPublicEvidenceFactRead, SavedPublicEvidenceFactRead], ...]:
    grouped: dict[str, list[SavedPublicEvidenceFactRead]] = {}
    for fact in facts:
        grouped.setdefault(fact.fact_key, []).append(fact)
    pairs: list[tuple[SavedPublicEvidenceFactRead, SavedPublicEvidenceFactRead]] = []
    for key in sorted(grouped):
        candidates = sorted(grouped[key], key=_fact_period_date, reverse=True)
        if len(candidates) >= 2:
            pairs.append((candidates[0], candidates[1]))
    return tuple(pairs)


def _statement_period_label(period: object) -> str:
    """Render C12's frozen period metadata without consulting display labels."""

    fiscal_period_end = getattr(period, "fiscal_period_end")
    period_type = getattr(period, "period_type")
    return (
        f"Fiscal period end: {fiscal_period_end.isoformat()}; period type: {period_type}"
        if period_type is not None
        else f"Fiscal period end: {fiscal_period_end.isoformat()}"
    )


def _fact_period_date(fact: SavedPublicEvidenceFactRead) -> date:
    label = fact.as_of_label or ""
    match = re.search(r"(?:report|observation) date:\s*(\d{4}-\d{2}-\d{2})", label, re.IGNORECASE)
    if match is None:
        return date.min
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return date.min


def _fact_unit(fact: SavedPublicEvidenceFactRead) -> str | None:
    if not fact.value_label:
        return None
    parts = fact.value_label.split(maxsplit=1)
    return parts[1] if len(parts) == 2 else None


def _number_with_unit(value: Decimal, unit: str) -> str:
    rendered = format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN), "f")
    return f"{rendered} {unit}"


def _direction(value: Decimal) -> str:
    if value > 0:
        return "increased"
    if value < 0:
        return "decreased"
    return "unchanged"


def _calc_event_window(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    sections = tuple(
        section
        for section in (
            _public_section(evidence, "public_events_calendar"),
            _economic_awareness_section(evidence),
        )
        if section is not None and section.availability in {"available", "limited"}
    )
    reference_date = evidence.source_snapshot.generated_at.date()
    if any(_section_has_legacy_event_candidates(section) for section in sections):
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("public_events_calendar", "economic_awareness_snapshot"),
            caveats=("event_slot_identity_not_available",),
            method_label="Frozen event-date recency calculation",
        )
    candidate_events = tuple(
        item
        for section in sections
        for item in _section_dates(section)
        if item[1] is not None
    )
    if not candidate_events:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("public_events_calendar", "economic_awareness_snapshot"),
            caveats=("event_window_not_available",),
            method_label="Frozen event-date recency calculation",
        )
    # The reviewed calculation-slot alias is not present on historical
    # normalized carriers yet. Fail the whole event calculation closed rather
    # than silently dropping an unaddressable event or deriving identity from
    # its carrier, date, label, or position.
    if any(not isinstance(item[2], str) or not item[2].strip() for item in candidate_events):
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=("public_events_calendar", "economic_awareness_snapshot"),
            caveats=("event_slot_identity_not_available",),
            method_label="Frozen event-date recency calculation",
        )
    event_dates = candidate_events
    values: list[dict[str, str]] = []
    as_of_labels: list[str] = []
    rendered_event_dates: list[date] = []
    caveats: list[str] = []
    for label, event_date, calculation_slot_ref in event_dates[:3]:
        assert event_date is not None and isinstance(calculation_slot_ref, str)
        event_slot_suffix = calculation_slot_ref
        days_from_snapshot = (reference_date - event_date).days
        if days_from_snapshot < 0:
            values.append(
                _value(
                    "event_timing_label",
                    f"{abs(days_from_snapshot)} days after the saved snapshot",
                    "timing",
                    slot_id=_instance_slot_id("event_timing_label", event_slot_suffix),
                )
            )
            caveats.append("event_after_saved_snapshot")
        else:
            values.append(
                _value(
                    "event_recency_label",
                    _humanized_recency(days_from_snapshot),
                    "recency",
                    slot_id=_instance_slot_id("event_recency_label", event_slot_suffix),
                )
            )
        values.append(
            _value(
                "event_date",
                event_date.isoformat(),
                "date",
                slot_id=_instance_slot_id("event_date", event_slot_suffix),
            )
        )
        if label:
            values.append(
                _value(
                    "event_name",
                    label,
                    "label",
                    slot_id=_instance_slot_id("event_name", event_slot_suffix),
                )
            )
        rendered_event_dates.append(event_date)
        as_of_labels.append(event_date.isoformat())
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=("public_events_calendar", "economic_awareness_snapshot"),
        method_label="Frozen event-date recency calculation",
        value_labels=tuple(values),
        caveats=tuple(dict.fromkeys((*[code for section in sections for code in section.caveat_codes], *caveats))),
        as_of_labels=tuple(dict.fromkeys(sorted(label for label in as_of_labels))),
        # The NEWEST event this result actually rendered. The snapshot's
        # generated_at is when the package was BUILT, which attributes a dated
        # observation to a moment no event occurred at -- it sits nine months after
        # the newest event in the reviewed fixture. Recency is still measured
        # against the snapshot; only the attribution moves.
        as_of=_frozen_observation_as_of(max(rendered_event_dates)) if rendered_event_dates else None,
    )


def _calc_freshness_inventory(
    *,
    request: ToolRequest,
    evidence: SavedEvidencePackageRead,
    entry: ToolRegistryEntry,
) -> ToolResult:
    keys = _PUBLIC_FRESHNESS_SECTION_BY_ROLE.get(request.requesting_role, ())
    ranks_dominant_limitation = request.requesting_role in _DOMINANT_LIMITATION_MATERIALITY_BY_ROLE
    results: list[dict[str, str]] = []
    as_of_labels: list[str] = []
    caveats: list[str] = []
    sections: list[tuple[int, int, str, SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead, date | None]] = []
    for tuple_index, key in enumerate(keys):
        section = _evidence_section(evidence, key)
        if section is None:
            continue
        availability = str(getattr(section, "availability", "not_reviewed"))
        if ranks_dominant_limitation and (
            availability == "not_applicable"
            or POLICY_SCOPE_NOT_REVIEWED_CAVEAT in section.caveat_codes
        ):
            continue
        section_slot_suffix = section.section_key
        results.append(
            _value(
                "freshness_inventory_item",
                f"{_safe_section_label(section)}: {getattr(section, 'freshness_label', 'not reviewed')}",
                "label",
                slot_id=_instance_slot_id("freshness_inventory_item", section_slot_suffix),
            )
        )
        if availability not in {"available", "limited"}:
            caveats.append("freshness_inventory_contains_unavailable_section")
        if ranks_dominant_limitation:
            freshness = _freshness_category_for_section(evidence, key, section)
            section_as_of = _section_observation_date(evidence, key, section)
            if freshness == "fresh" and section_as_of is None:
                freshness = "unknown"
            tier = _freshness_tier(availability, freshness, section_as_of)
            sections.append((tier, tuple_index, freshness, section, section_as_of))
            if section_as_of is not None:
                days = abs((evidence.source_snapshot.generated_at.date() - section_as_of).days)
                results.append(
                    _value(
                        "humanized_recency_label",
                        _humanized_recency(days),
                        "recency",
                        slot_id=_instance_slot_id("humanized_recency_label", section_slot_suffix),
                    )
                )
                as_of_labels.append(section_as_of.isoformat())
        else:
            legacy_as_of = getattr(section, "as_of", None)
            if legacy_as_of is not None:
                days = abs((evidence.source_snapshot.generated_at.date() - legacy_as_of.date()).days)
                results.append(
                    _value(
                        "humanized_recency_label",
                        _humanized_recency(days),
                        "recency",
                        slot_id=_instance_slot_id("humanized_recency_label", section_slot_suffix),
                    )
                )
                as_of_labels.append(legacy_as_of.date().isoformat())
    if not results:
        return _unable_result(
            request=request,
            entry=entry,
            evidence_refs=(),
            caveats=("freshness_inventory_not_available",),
            method_label="Frozen role-visible freshness inventory",
        )
    value_labels = tuple(results)
    dominant_observed_on: date | None = None
    if ranks_dominant_limitation:
        dominant_statement = _dominant_freshness_statement(
            requesting_role=request.requesting_role,
            sections=tuple(sections),
        )
        # An empty statement means the ranking could not be established. The row is
        # omitted rather than filled, so the report says the dominant limitation
        # could not be determined -- which is true -- instead of naming one it
        # cannot establish.
        if dominant_statement:
            value_labels = (*value_labels, _value("dominant_limitation", dominant_statement, "label"))
            # Only the date this SENTENCE names. A withheld statement grounds
            # nothing, so the date is resolved beside the row it belongs to rather
            # than alongside it.
            dominant_observed_on = _dominant_limitation_observation_date(
                requesting_role=request.requesting_role,
                sections=tuple(sections),
            )
    return _available_result(
        request=request,
        entry=entry,
        evidence_refs=keys,
        method_label="Frozen role-visible freshness inventory",
        value_labels=value_labels,
        caveats=tuple(dict.fromkeys(caveats)),
        as_of_labels=tuple(dict.fromkeys(as_of_labels)) or ("saved review time",),
        # C15 is CONDITIONAL, unlike C6-C10 and C14 which are dated whenever they
        # resolve. The inventory's own collected_at and the literal "saved review
        # time" are not observations, so the only qualifying anchor is the exact
        # frozen date the emitted dominant_limitation names. When that sentence
        # names none -- a lane not reviewed, or reviewed with incomplete coverage
        # -- the result stays undated and its rows are correctly not offerable,
        # even though sibling rows in the same inventory carry dates.
        as_of=_frozen_observation_as_of(dominant_observed_on) if dominant_observed_on is not None else None,
    )


def _freshness_category_for_section(
    evidence: SavedEvidencePackageRead,
    key: str,
    section: SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead,
) -> str:
    if isinstance(section, SavedPublicEvidenceSectionRead):
        if section.section_key == "public_market_context" and "eod_not_live_prices" in section.caveat_codes:
            return "eod_only"
        return section.freshness_category
    if key == "market_quote_freshness":
        quote = evidence.current_quote
        if quote is not None:
            return {"fresh": "fresh", "outdated": "stale", "unknown": "unknown"}[quote.freshness_status]
    if "eod_not_live_prices" in section.caveat_codes:
        return "eod_only"
    return "unknown"


def _freshness_tier(availability: str, freshness: str, observation_date: date | None = None) -> int:
    if availability in {"not_available", "not_reviewed"}:
        return 1
    if availability == "limited":
        return 2
    if availability == "available" and freshness == "fresh" and observation_date is not None:
        return 4
    return 3


def _section_observation_date(
    evidence: SavedEvidencePackageRead,
    key: str,
    section: SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead,
) -> date | None:
    if isinstance(section, SavedPublicEvidenceSectionRead):
        return section.as_of.date() if section.as_of is not None else None
    if key == "market_quote_freshness" and evidence.current_quote is not None:
        observed_at = evidence.current_quote.observed_at
        return observed_at.date() if observed_at is not None else None
    return None


_DominantSection = tuple[int, int, str, "SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead", "date | None"]


def _dominant_freshness_winner(
    *,
    requesting_role: str,
    sections: tuple[_DominantSection, ...],
) -> _DominantSection | None:
    """The single ranked section the dominant statement is about, or None.

    Factored out so the statement and the date that GROUNDS it are chosen by one
    ranking. Two rankings would be two answers to "which section is dominant", and
    a report could then attribute a sentence about one lane to another lane's
    observation date -- a wrong date on a true sentence, which is worse than no
    date at all.
    """

    materiality = _DOMINANT_LIMITATION_MATERIALITY_BY_ROLE.get(requesting_role)
    if materiality is None:
        raise ValueError(f"no reviewed dominant-limitation materiality order for {requesting_role}")
    materiality_index = {key: index for index, key in enumerate(materiality)}
    rankable_section_keys = {section.section_key for *_rest, section, _observation_date in sections}
    uncovered_section_keys = rankable_section_keys.difference(materiality_index)
    if uncovered_section_keys:
        # WITHHOLD THE CLAIM, NOT THE REPORT. Deliberate; decided in review --
        # do not simplify. Ranking over a set that quietly excludes an unranked
        # section can name the WRONG dominant
        # limitation -- a label asserting more than the system knows -- so silent
        # degradation is not an option. Aborting the whole report to avoid one
        # missing sentence fails the reader harder than the missing sentence does.
        # So the statement alone is withheld and the rest of the inventory renders.
        # The closed public vocabulary is covered at import time, so this can only
        # fire for a genuinely open private section key.
        return None

    def sort_key(item: _DominantSection) -> tuple[object, ...]:
        tier, tuple_index, freshness, _section, observation_date = item
        # Only Tier 3 uses age before materiality; the other tiers are ranked by
        # the reviewed per-role materiality order, then the existing tuple order.
        if tier == 3:
            age_key = (
                _FRESHNESS_SEVERITY_ORDER.get(freshness, len(_FRESHNESS_SEVERITY_ORDER)),
                observation_date is None,
                observation_date or date.max,
            )
        else:
            age_key = (0, False, date.max)
        return (tier, *age_key, materiality_index[_section.section_key], tuple_index)

    return min(sections, key=sort_key)


def _dominant_limitation_observation_date(
    *,
    requesting_role: str,
    sections: tuple[_DominantSection, ...],
) -> date | None:
    """The EXACT frozen observation date the dominant statement rests on, if any.

    Only the date the sentence itself names qualifies:

      Tier 4  names the OLDEST reviewed observation across the lanes -- that date.
      Tier 3  names the winning lane's own observation -- that date, or None when
              the sentence says "an unknown date".
      Tier 1  "was not reviewed" / "could not be supplied" -- names no observation.
      Tier 2  "reviewed with incomplete coverage" -- names no observation.

    Tiers 1 and 2 return None even when a SIBLING inventory row is dated. Borrowing
    that date would attribute a sentence about an absent lane to a different lane's
    observation, and the reader-facing row would carry a date nothing in it was
    observed on. An undated limitation is not offerable, and that is the correct
    outcome rather than a gap to fill.

    Never the first, the newest, an unrelated oldest, the build time, the current
    time, collected_at, or read time.
    """

    winner = _dominant_freshness_winner(requesting_role=requesting_role, sections=sections)
    if winner is None:
        return None
    tier, _tuple_index, _freshness, _section, observation_date = winner
    if tier == 4:
        observation_dates = tuple(item[4] for item in sections if item[4] is not None)
        # The statement builder raises rather than render a Tier-4 sentence over an
        # undated section, so this cannot normally differ. It fails closed anyway:
        # an unattributed row costs the reader a line, a wrong date costs trust.
        return min(observation_dates) if len(observation_dates) == len(sections) else None
    if tier == 3:
        return observation_date
    return None


def _dominant_freshness_statement(
    *,
    requesting_role: str,
    sections: tuple[_DominantSection, ...],
) -> str:
    from app.services.reports.display_labels import display_label_for_code, display_label_for_section

    winner = _dominant_freshness_winner(requesting_role=requesting_role, sections=sections)
    if winner is None:
        # WITHHOLD THE CLAIM, NOT THE REPORT. Ranking over a set that quietly
        # excludes an unranked section can name the WRONG dominant limitation -- a
        # label asserting more than the system knows.
        return ""
    tier, _tuple_index, freshness, section, observation_date = winner
    label = display_label_for_section(section.section_key)
    if tier == 4:
        observation_dates = tuple(item[4] for item in sections if item[4] is not None)
        if len(observation_dates) != len(sections):
            raise ValueError("fresh sections require observation dates before Tier-4 rendering")
        oldest = min(observation_dates)
        return f"All reviewed public lanes for this section were available, with the oldest observation dated {oldest.isoformat()}."
    if tier == 1:
        if section.availability == "not_reviewed":
            return f"{label} was not reviewed for this report."
        return f"{label} could not be supplied by its source for this report."
    if tier == 2:
        return f"{label} was reviewed with incomplete coverage."
    observed = observation_date.isoformat() if observation_date is not None else "an unknown date"
    return f"{label} is the oldest input this section rests on, observed {observed}, categorized {display_label_for_code(freshness)}."


def _available_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    evidence_refs: tuple[str, ...],
    method_label: str,
    value_labels: tuple[dict[str, str], ...],
    caveats: tuple[str, ...] = (),
    as_of_labels: tuple[str, ...] = ("saved review time",),
    as_of: datetime | None = None,
) -> ToolResult:
    return _calculation_result(
        request=request,
        entry=entry,
        status="ok",
        availability="available",
        outcome="available",
        evidence_refs=evidence_refs,
        method_label=method_label,
        value_labels=value_labels,
        caveats=caveats,
        as_of_labels=as_of_labels,
        as_of=as_of,
    )


def _unable_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    evidence_refs: tuple[str, ...],
    caveats: tuple[str, ...],
    method_label: str,
    as_of_labels: tuple[str, ...] = ("saved review time",),
) -> ToolResult:
    return _calculation_result(
        request=request,
        entry=entry,
        status="unavailable",
        availability="not_available",
        outcome="unable_to_verify",
        evidence_refs=evidence_refs,
        method_label=method_label,
        value_labels=(),
        caveats=caveats,
        as_of_labels=as_of_labels,
    )


def _not_applicable_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    evidence_refs: tuple[str, ...],
    caveats: tuple[str, ...],
    method_label: str,
) -> ToolResult:
    return _calculation_result(
        request=request,
        entry=entry,
        status="ok",
        availability="not_applicable",
        outcome="not_applicable",
        evidence_refs=evidence_refs,
        method_label=method_label,
        value_labels=(),
        caveats=caveats,
    )


def _calculation_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    status: str,
    availability: str,
    outcome: str,
    evidence_refs: tuple[str, ...],
    method_label: str,
    value_labels: tuple[dict[str, str], ...],
    caveats: tuple[str, ...],
    as_of_labels: tuple[str, ...] = ("saved review time",),
    as_of: datetime | None = None,
) -> ToolResult:
    evidence_tier = "public" if entry.tool_name in _PUBLIC_CALC_TOOL_NAMES else "agent_safe"
    return ToolResult(
        tool_name=entry.tool_name,
        role_name=request.requesting_role,
        status=status,
        evidence_tier=evidence_tier,
        data_mode=evidence_tier,
        source_key=P36_CALC_SOURCE_KEY,
        source_label=P36_CALC_SOURCE_LABEL,
        availability=availability,
        # The dated attribution the reader-facing projection requires. Without it
        # the row renders "as-of unavailable" and schemas/reports.py:3456 drops it,
        # so a fully grounded figure never reaches the reader.
        as_of=as_of,
        caveat_codes=caveats,
        evidence_refs=evidence_refs,
        summary_payload={
            "calc_name": entry.tool_name,
            "inputs_used": evidence_refs,
            "value_labels": value_labels,
            "method_label": method_label,
            "as_of_labels": as_of_labels,
            "caveats": caveats,
            "outcome": outcome,
            "invocation_args": dict(sorted(request.args.items())),
        },
        provenance="frozen_saved_evidence",
        is_mock=False,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def _dimension_and_bucket(value: str | None) -> tuple[str, str | None]:
    raw = (value or "industry").strip()
    if ":" in raw:
        dimension, bucket = (part.strip() for part in raw.split(":", 1))
    else:
        dimension, bucket = raw, None
    normalized = dimension.lower().replace("-", "_").replace(" ", "_")
    if normalized not in {"single_name", "industry", "sector"}:
        normalized = "industry"
    return normalized, bucket or None


def _select_bucket(rows: tuple[_ExposureRow, ...], bucket: str | None) -> _ExposureRow | None:
    if bucket is not None:
        expected = bucket.lower()
        return next((row for row in rows if row.label.lower() == expected), None)
    candidates = tuple(row for row in rows if row.label.lower() not in {"cash", "other"}) or rows
    return max(candidates, key=lambda row: row.after_value, default=None)


def _table_rows(section: SavedEvidenceSectionRead, dimension: str) -> tuple[_ExposureRow, ...]:
    if section.availability not in {"available", "limited"}:
        return ()
    active_dimension: str | None = None
    rows: list[_ExposureRow] = []
    for label in section.detail_labels:
        if _EXPOSURE_TABLE_HEADER in label:
            active_dimension = _table_dimension(label)
            continue
        if active_dimension != dimension:
            continue
        parsed = _parse_exposure_row(label)
        if parsed is not None:
            rows.append(parsed)
    return tuple(rows)


def _table_dimension(label: str) -> str | None:
    lowered = label.lower()
    if "single-name" in lowered or "single name" in lowered:
        return "single_name"
    if "industry" in lowered:
        return "industry"
    if "sector" in lowered:
        return "sector"
    return None


def _parse_exposure_row(label: str) -> _ExposureRow | None:
    cells = tuple(cell.strip().rstrip(".") for cell in label.split(" | "))
    if len(cells) != 6 or not cells[0]:
        return None
    values = tuple(_decimal(cell) for cell in cells[1:])
    if any(value is None for value in values):
        return None
    before, before_percent, trade_delta, after, after_percent = values
    assert before is not None and before_percent is not None and trade_delta is not None and after is not None and after_percent is not None
    return _ExposureRow(cells[0], before, before_percent, trade_delta, after, after_percent)


def _decimal(value: str) -> Decimal | None:
    normalized = value.replace("$", "").replace("%", "").replace(",", "").strip()
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _value(
    fact_key: str,
    value_label: str,
    unit_label: str,
    *,
    slot_id: str | None = None,
) -> dict[str, str]:
    return {
        "fact_key": fact_key,
        "slot_id": slot_id or fact_key,
        "value_label": value_label,
        "unit_label": unit_label,
    }


def _instance_slot_id(fact_key: str, discriminator: str) -> str:
    """Bind a multi-instance value to its reviewed source identity."""

    return f"{fact_key}__{discriminator}"


def _dollars(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN):f} dollars"


def _percent(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.1'), rounding=ROUND_HALF_EVEN):f} percent"


def _ratio(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN):f}"


def _public_section(
    evidence: SavedEvidencePackageRead,
    key: str,
) -> SavedPublicEvidenceSectionRead | None:
    public_evidence = evidence.public_evidence
    if public_evidence is None:
        return None
    section = getattr(public_evidence, key, None)
    return section if isinstance(section, SavedPublicEvidenceSectionRead) else None


def _economic_awareness_section(
    evidence: SavedEvidencePackageRead,
) -> SavedEvidenceSectionRead | None:
    """Resolve the carrier-backed economic section from frozen public evidence."""

    public_evidence = evidence.public_evidence
    if public_evidence is None:
        return None
    section = public_evidence.economic_awareness_snapshot
    return section if isinstance(section, SavedEvidenceSectionRead) else None


def _evidence_section(
    evidence: SavedEvidencePackageRead,
    key: str,
) -> SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead | None:
    public_section = _public_section(evidence, key)
    if public_section is not None:
        return public_section
    section = getattr(evidence, key, None)
    return section if isinstance(section, SavedEvidenceSectionRead) else None


def _public_snapshot_unavailable_result(
    *,
    request: ToolRequest,
    entry: ToolRegistryEntry,
    evidence_ref: str,
    section: SavedPublicEvidenceSectionRead | None,
    unavailable_caveat: str,
    method_label: str,
) -> ToolResult:
    caveats = list(section.caveat_codes) if section is not None else []
    caveats.append(unavailable_caveat)
    return _unable_result(
        request=request,
        entry=entry,
        evidence_refs=(evidence_ref,),
        caveats=tuple(dict.fromkeys(caveats)),
        method_label=method_label,
    )


def _fact_decimal(fact: SavedPublicEvidenceFactRead | None) -> Decimal | None:
    if fact is None or not fact.value_label:
        return None
    token = fact.value_label.replace(",", "").split(maxsplit=1)[0]
    try:
        return Decimal(token)
    except (InvalidOperation, ValueError):
        return None


def _fact_as_of_labels(*facts: SavedPublicEvidenceFactRead | None) -> tuple[str, ...]:
    return tuple(fact.as_of_label for fact in facts if fact is not None and fact.as_of_label)


def _section_dates(
    section: SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead,
) -> tuple[tuple[str | None, date | None, str | None], ...]:
    # Event-window emission requires the separately minted calculation-slot
    # alias. Historical carriers do not have it and therefore fail closed in
    # _calc_event_window; this helper never returns the raw carrier reference.
    return tuple(
        (event.event_label, event.event_date, getattr(event, "calculation_slot_ref", None))
        for event in section.normalized_events
    )


def _section_has_legacy_event_candidates(
    section: SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead,
) -> bool:
    """Detect unaddressable legacy event markers without interpreting them."""

    if section.normalized_events:
        return False
    facts = getattr(section, "facts", ())
    if any(fact.fact_key in {"filing_date", "event_date", "release_date"} for fact in facts):
        return True
    return any("date" in label.lower() for label in section.detail_labels)


def _date_from_text(value: str) -> date | None:
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", value)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _humanized_recency(days: int) -> str:
    if 75 <= days <= 105:
        return f"{days} days (one quarter) old"
    elif 25 <= days <= 35:
        return f"{days} days (one month) old"
    elif days == 1:
        return "1 day old"
    return f"{days} days old"


def _safe_section_label(section: SavedEvidenceSectionRead | SavedPublicEvidenceSectionRead) -> str:
    # The source section label is already storage-validated. This helper only
    # chooses it for the frozen envelope; display rendering remains mapped.
    return section.section_label
