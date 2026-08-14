from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.schemas.reports import (
    SavedCurrentQuoteRead,
    SavedDeterministicReviewSummaryRead,
    SavedEvidencePackageRead,
)
from app.services.market_data.eod_history import EodBar, build_market_context_snapshot, normalize_eod_history_rows
from app.services.market_data.models import StockQuoteSnapshot
from app.services.market_data.quote_freeze import (
    FrozenReviewQuoteInputs,
    NyseSessionCalendar,
    classify_bar_completion,
    compare_frozen_quote_to_eod,
    freeze_current_quote_once,
    frozen_current_quote_payload,
    normalize_frozen_current_quote,
    select_review_quote,
    select_review_quote_for_evidence,
)
from tests.unit.test_report_agent_schemas import _saved_review_artifact


pytestmark = [pytest.mark.unit]


COLLECTED_AT = datetime(2026, 8, 3, 15, 5, tzinfo=UTC)
OBSERVED_AT = datetime(2026, 8, 3, 15, tzinfo=UTC)


def _quote(*, observed_at: datetime | None = OBSERVED_AT, data_mode: str = "synthetic") -> StockQuoteSnapshot:
    return StockQuoteSnapshot(
        symbol="XYZ",
        provider="synthetic",
        quote_time=observed_at,
        received_at=COLLECTED_AT,
        data_mode=data_mode,
        freshness_status="fresh" if observed_at is not None else "unknown",
        actionability_status="analysis_only",
        currency="USD",
        last=Decimal("392.00"),
        coverage_status="limited_source",
    )


def _frozen_quote(
    *,
    observed_at: datetime | None = OBSERVED_AT,
    data_mode: str = "synthetic",
    now: datetime = COLLECTED_AT,
    session_state: str = "open_session",
    session_complete: bool = False,
    currency: str = "USD",
    price_basis: str = "as_traded",
):
    quote = _quote(observed_at=observed_at, data_mode=data_mode)
    if currency != quote.currency:
        quote = StockQuoteSnapshot(
            symbol=quote.symbol,
            provider=quote.provider,
            quote_time=quote.quote_time,
            received_at=quote.received_at,
            data_mode=quote.data_mode,
            freshness_status=quote.freshness_status,
            actionability_status=quote.actionability_status,
            currency=currency,
            last=quote.last,
            coverage_status=quote.coverage_status,
        )
    return normalize_frozen_current_quote(
        quote,
        price=quote.last or "392.00",
        price_basis=price_basis,
        source_label="Synthetic quote source",
        collected_at=COLLECTED_AT,
        provider_status="available",
        session_state=session_state,
        session_complete=session_complete,
        now=now,
    )


def test_quote_is_acquired_once_and_normalized_into_frozen_fields() -> None:
    calls: list[str] = []

    frozen = freeze_current_quote_once(
        lambda: (calls.append("quote") or _quote()),
        price="392.00",
        price_basis="as_traded",
        source_label="Synthetic quote source",
        collected_at=COLLECTED_AT,
        provider_status="available",
        session_state="open_session",
        session_complete=False,
        now=COLLECTED_AT,
    )

    assert calls == ["quote"]
    assert frozen.symbol == "XYZ"
    assert frozen.price == Decimal("392.00")
    assert frozen.currency == "USD"
    assert frozen.observed_at == OBSERVED_AT
    assert frozen.collected_at == COLLECTED_AT
    assert frozen.freshness_status == "fresh"
    assert frozen.session_state == "open_session"
    assert frozen.session_complete is False


def test_saved_quote_fields_round_trip_and_historical_summary_stays_unavailable() -> None:
    frozen = _frozen_quote()
    saved = SavedCurrentQuoteRead(
        symbol=frozen.symbol,
        price=format(frozen.price, "f"),
        currency=frozen.currency,
        price_basis=frozen.price_basis,
        observed_at=frozen.observed_at,
        collected_at=frozen.collected_at,
        source_label=frozen.source_label,
        data_mode=frozen.data_mode,
        provider_status=frozen.provider_status,
        freshness_status=frozen.freshness_status,
        session_state=frozen.session_state,
        session_complete=frozen.session_complete,
        retention_classification=frozen.retention_classification,
        display_rights_classification=frozen.display_rights_classification,
    )
    assert saved.model_dump(mode="json")["price"] == "392.00"
    artifact = _saved_review_artifact(
        deterministic_summary=SavedDeterministicReviewSummaryRead(
            supported_flow="covered_call",
            review_flow_label="Covered call",
            symbol_or_underlying="XYZ",
            review_actionability_status="analysis_only",
            actionability_label="Analysis-only review",
            report_status="generated",
            caveat_codes=(),
            current_quote=saved,
        )
    )
    package = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    assert package.current_quote == saved
    historical = SavedDeterministicReviewSummaryRead(
        supported_flow="covered_call",
        review_flow_label="Covered call",
        symbol_or_underlying="XYZ",
        review_actionability_status="analysis_only",
        actionability_label="Analysis-only review",
        report_status="generated",
        caveat_codes=(),
    )
    assert historical.current_quote is None


def test_evidence_quote_selection_requires_expected_and_agreeing_symbols() -> None:
    live = _frozen_quote(session_state="open_session")
    previous_close = _frozen_quote(session_state="completed_session", session_complete=True)

    assert (
        select_review_quote_for_evidence(
            FrozenReviewQuoteInputs(live_quote=live, previous_completed_close=previous_close),
            expected_symbol="XYZ",
        )
        is live
    )
    assert (
        select_review_quote_for_evidence(
            FrozenReviewQuoteInputs(live_quote=live, previous_completed_close=previous_close),
            expected_symbol="ABC",
        )
        is None
    )
    assert (
        select_review_quote_for_evidence(
            FrozenReviewQuoteInputs(live_quote=live, previous_completed_close=replace(previous_close, symbol="ABC")),
            expected_symbol="XYZ",
        )
        is None
    )


def test_frozen_evidence_readback_uses_only_the_selected_saved_quote() -> None:
    selected = _frozen_quote(session_state="open_session")
    artifact = _saved_review_artifact(
        deterministic_summary=SavedDeterministicReviewSummaryRead(
            supported_flow="covered_call",
            review_flow_label="Covered call",
            symbol_or_underlying="XYZ",
            review_actionability_status="analysis_only",
            actionability_label="Analysis-only review",
            report_status="generated",
            caveat_codes=(),
            current_quote=SavedCurrentQuoteRead.model_validate(frozen_current_quote_payload(selected)),
        )
    )

    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)

    assert evidence.current_quote is not None
    assert evidence.current_quote.observed_at == OBSERVED_AT
    assert evidence.current_quote.price == "392.00"


def test_frozen_evidence_readback_preserves_historical_quote_absence() -> None:
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_saved_review_artifact())

    assert evidence.current_quote is None


def test_completed_daily_indicators_exclude_explicit_partial_bar() -> None:
    bars = (
        EodBar(
            "XYZ", date(2026, 7, 30), Decimal("1"), Decimal("2"), Decimal("1"), Decimal("1.5"), 10,
            "completed_session",
        ),
        EodBar(
            "XYZ", date(2026, 7, 31), Decimal("2"), Decimal("3"), Decimal("2"), Decimal("2.5"), 10,
            "completed_session",
        ),
        EodBar(
            "XYZ", date(2026, 8, 3), Decimal("3"), Decimal("4"), Decimal("3"), Decimal("99"), 10,
            "partial_session",
        ),
    )
    snapshot = build_market_context_snapshot(
        "XYZ",
        bars,
        collected_at=datetime(2026, 8, 3, 15, 5, tzinfo=UTC),
    )

    assert snapshot.row_count == 2
    assert snapshot.values["latest_close"] == 2.5


def test_date_only_same_day_row_is_partial_not_completed() -> None:
    rows = (
        {"date": "2026-08-03", "open": "1", "high": "2", "low": "1", "close": "1.5", "volume": 10},
        {"date": "2026-08-04", "open": "2", "high": "3", "low": "2", "close": "2.5", "volume": 10},
    )
    bars = normalize_eod_history_rows(
        rows,
        symbol="XYZ",
        collected_at=datetime(2026, 8, 4, 15, 30, tzinfo=UTC),
    )

    assert bars[-1].completion_status == "partial_session"
    assert bars[0].completion_status == "completed_session"


def test_exchange_calendar_handles_holiday_without_promoting_holiday_bar() -> None:
    calendar = NyseSessionCalendar()
    holiday = date(2026, 7, 3)
    assert calendar.session_for(holiday).is_trading_day is False
    assert classify_bar_completion(
        bar_date=holiday,
        collected_at=datetime(2026, 7, 3, 18, tzinfo=UTC),
        calendar=calendar,
    ) == "unknown"
    quote = _frozen_quote(
        observed_at=datetime(2026, 7, 3, 18, tzinfo=UTC),
        now=datetime(2026, 7, 3, 18, 5, tzinfo=UTC),
        session_state="after_hours",
    )
    assert compare_frozen_quote_to_eod(
        quote,
        eod_price=Decimal("390"),
        eod_currency="USD",
        eod_price_basis="as_traded",
        eod_date=date(2026, 7, 2),
    ) == "above"


def test_early_close_requires_close_time_to_mark_bar_complete() -> None:
    early_close_day = date(2026, 11, 27)
    calendar = NyseSessionCalendar()
    session = calendar.session_for(early_close_day)
    assert session.is_early_close is True
    assert classify_bar_completion(
        bar_date=early_close_day,
        collected_at=datetime(2026, 11, 27, 17, 30, tzinfo=UTC),
        calendar=calendar,
    ) == "partial_session"
    assert classify_bar_completion(
        bar_date=early_close_day,
        collected_at=datetime(2026, 11, 27, 18, 45, tzinfo=UTC),
        calendar=calendar,
    ) == "completed_session"


@pytest.mark.parametrize(
    ("session_state", "observed_at"),
    (
        ("after_hours", datetime(2026, 8, 3, 21, tzinfo=UTC)),
        ("pre_market", datetime(2026, 8, 3, 12, tzinfo=UTC)),
    ),
)
def test_non_completed_quote_states_are_observation_anchored(session_state: str, observed_at: datetime) -> None:
    frozen = _frozen_quote(
        observed_at=observed_at,
        now=observed_at + timedelta(minutes=5),
        session_state=session_state,
    )
    assert frozen.session_state == session_state
    assert frozen.session_complete is False
    assert frozen.observed_at == observed_at


@pytest.mark.parametrize(
    ("eod_currency", "eod_price_basis"),
    (("EUR", "as_traded"), ("USD", "split_adjusted"), (None, "as_traded"), ("USD", None)),
)
def test_quote_eod_comparison_fails_closed_on_currency_or_basis(
    eod_currency: str | None,
    eod_price_basis: str | None,
) -> None:
    assert compare_frozen_quote_to_eod(
        _frozen_quote(),
        eod_price=Decimal("390"),
        eod_currency=eod_currency,
        eod_price_basis=eod_price_basis,
        eod_date=date(2026, 8, 2),
    ) is None


def test_same_date_quote_and_eod_remain_distinct_without_price_move() -> None:
    quote = _frozen_quote()
    assert compare_frozen_quote_to_eod(
        quote,
        eod_price=Decimal("390"),
        eod_currency="USD",
        eod_price_basis="as_traded",
        eod_date=OBSERVED_AT.date(),
    ) is None


def test_open_session_uses_live_quote_and_closed_session_uses_prior_close() -> None:
    live = _frozen_quote(session_state="open_session")
    prior_close = _frozen_quote(
        observed_at=datetime(2026, 7, 31, 20, tzinfo=UTC),
        now=COLLECTED_AT,
        session_state="completed_session",
        session_complete=True,
        data_mode="eod",
    )

    assert select_review_quote(live_quote=live, previous_completed_close=prior_close) is live
    assert select_review_quote(
        live_quote=_frozen_quote(
            observed_at=datetime(2026, 8, 3, 21, tzinfo=UTC),
            now=datetime(2026, 8, 3, 21, 5, tzinfo=UTC),
            session_state="after_hours",
        ),
        previous_completed_close=prior_close,
    ) is prior_close


def test_quote_selection_rejects_unproven_previous_close() -> None:
    with pytest.raises(ValueError, match="completed frozen session"):
        select_review_quote(
            live_quote=None,
            previous_completed_close=_frozen_quote(),
        )


def test_different_date_quote_and_eod_compare_without_collapsing_timestamps() -> None:
    quote = _frozen_quote()
    relationship = compare_frozen_quote_to_eod(
        quote,
        eod_price=Decimal("390"),
        eod_currency="USD",
        eod_price_basis="as_traded",
        eod_date=date(2026, 8, 2),
    )
    assert relationship == "above"
    assert quote.observed_at == OBSERVED_AT


@pytest.mark.parametrize(
    ("observed_at", "expected"),
    ((datetime(2026, 8, 3, 14, tzinfo=UTC), "outdated"), (None, "unknown")),
)
def test_quote_freshness_distinguishes_known_old_age_from_unknown(
    observed_at: datetime | None,
    expected: str,
) -> None:
    frozen = _frozen_quote(
        observed_at=observed_at,
        now=COLLECTED_AT,
        session_state="unknown" if observed_at is None else "open_session",
    )
    assert frozen.freshness_status == expected


def test_delayed_transport_mode_does_not_override_age_freshness() -> None:
    recent = _frozen_quote(
        data_mode="delayed",
        observed_at=datetime(2026, 8, 3, 15, tzinfo=UTC),
        now=datetime(2026, 8, 3, 15, 10, tzinfo=UTC),
    )
    old = _frozen_quote(
        data_mode="delayed",
        observed_at=datetime(2026, 8, 3, 9, tzinfo=UTC),
        now=datetime(2026, 8, 3, 15, 5, tzinfo=UTC),
    )

    assert recent.data_mode == "delayed"
    assert recent.freshness_status == "fresh"
    assert old.freshness_status == "outdated"


def test_delayed_transport_mode_without_observation_time_is_unknown() -> None:
    frozen = _frozen_quote(
        observed_at=None,
        data_mode="delayed",
        now=COLLECTED_AT,
        session_state="unknown",
    )

    assert frozen.data_mode == "delayed"
    assert frozen.freshness_status == "unknown"
