"""Backend-owned normalization for one frozen equity quote.

The quote fact is deliberately separate from daily bars.  This module has no
provider or persistence behavior; callers supply the already acquired quote
and the session calendar decision used to normalize it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from collections.abc import Callable
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from app.services.market_data.models import DataMode, StockQuoteSnapshot


PriceBasis = Literal["as_traded", "split_adjusted", "split_and_dividend_adjusted"]
QuoteSessionState = Literal["completed_session", "open_session", "pre_market", "after_hours", "unknown"]
QuoteFreshnessStatus = Literal["fresh", "outdated", "unknown"]
QuoteProviderStatus = Literal["available", "unavailable", "error", "unknown", "not_applicable"]
RetentionClassification = Literal["frozen_review_evidence", "not_reviewed"]
DisplayRightsClassification = Literal["not_reviewed", "internal_only", "display_cleared"]
BarCompletionStatus = Literal["completed_session", "partial_session", "unknown"]
QuoteEodRelationship = Literal["above", "below", "equal"]

NYSE_TZ = ZoneInfo("America/New_York")
_REGULAR_OPEN = time(9, 30)
_REGULAR_CLOSE = time(16, 0)
_EARLY_CLOSE = time(13, 0)
_QUOTE_FRESHNESS_MAX_AGE = timedelta(minutes=15)


@dataclass(frozen=True)
class ExchangeSession:
    session_date: date
    opens_at: datetime | None
    closes_at: datetime | None
    is_trading_day: bool
    is_early_close: bool = False


class ExchangeSessionCalendar(Protocol):
    def session_for(self, session_date: date) -> ExchangeSession:
        """Return the reviewed session schedule for one civil date."""


class NyseSessionCalendar:
    """Small dependency-free NYSE session calendar for quote/EOD gating.

    The implementation covers the recurring U.S. exchange holidays and the
    standard early-close fixtures used by this boundary.  It is intentionally
    separate from freshness labeling so a date is never treated as complete
    without a session close and collection time proving completion.
    """

    def session_for(self, session_date: date) -> ExchangeSession:
        weekday = session_date.weekday()
        if weekday >= 5 or session_date in _nyse_holidays(session_date.year):
            return ExchangeSession(session_date, None, None, False)
        early_close = session_date in _nyse_early_close_dates(session_date.year)
        open_at = datetime.combine(session_date, _REGULAR_OPEN, tzinfo=NYSE_TZ)
        close_at = datetime.combine(session_date, _EARLY_CLOSE if early_close else _REGULAR_CLOSE, tzinfo=NYSE_TZ)
        return ExchangeSession(session_date, open_at, close_at, True, early_close)


@dataclass(frozen=True)
class FrozenCurrentQuote:
    symbol: str
    price: Decimal
    currency: str
    price_basis: PriceBasis
    observed_at: datetime | None
    collected_at: datetime
    source_label: str
    data_mode: DataMode
    provider_status: QuoteProviderStatus
    freshness_status: QuoteFreshnessStatus
    session_state: QuoteSessionState
    session_complete: bool
    retention_classification: RetentionClassification
    display_rights_classification: DisplayRightsClassification


@dataclass(frozen=True)
class FrozenReviewQuoteInputs:
    """The separately frozen facts supplied to one review quote selection."""

    live_quote: FrozenCurrentQuote | None
    previous_completed_close: FrozenCurrentQuote | None


def normalize_frozen_current_quote(
    quote: StockQuoteSnapshot,
    *,
    price: Decimal | str | int | float,
    price_basis: PriceBasis,
    source_label: str,
    collected_at: datetime,
    provider_status: str,
    session_state: QuoteSessionState,
    session_complete: bool,
    retention_classification: RetentionClassification = "frozen_review_evidence",
    display_rights_classification: DisplayRightsClassification = "not_reviewed",
    now: datetime | None = None,
) -> FrozenCurrentQuote:
    """Normalize an explicitly sourced quote without inferring its semantics."""

    normalized_price = _positive_decimal(price)
    normalized_currency = quote.currency.strip().upper()
    if len(normalized_currency) != 3 or not normalized_currency.isalpha():
        raise ValueError("quote currency must be normalized and present")
    if not source_label.strip() or any(char in source_label for char in "\r\n"):
        raise ValueError("quote source label must be safe descriptive text")
    if price_basis not in {"as_traded", "split_adjusted", "split_and_dividend_adjusted"}:
        raise ValueError("quote price basis is not approved")
    if session_state not in {"completed_session", "open_session", "pre_market", "after_hours", "unknown"}:
        raise ValueError("quote session state is not approved")
    normalized_provider_status = provider_status.strip() or "unknown"
    if normalized_provider_status not in {"available", "unavailable", "error", "unknown", "not_applicable"}:
        raise ValueError("quote provider status is not approved")
    if retention_classification not in {"frozen_review_evidence", "not_reviewed"}:
        raise ValueError("quote retention classification is not approved")
    if display_rights_classification not in {"not_reviewed", "internal_only", "display_cleared"}:
        raise ValueError("quote display-rights classification is not approved")
    if session_state == "completed_session" and not session_complete:
        raise ValueError("completed-session quote must be marked complete")
    if session_state != "completed_session" and session_complete:
        raise ValueError("only a completed-session quote may be marked complete")
    if quote.quote_time is None and session_state != "unknown":
        raise ValueError("quote session state requires an observation timestamp")
    freshness_status = _quote_freshness_status(
        observed_at=quote.quote_time,
        collected_at=collected_at,
        now=now or collected_at,
        data_mode=quote.data_mode,
    )
    return FrozenCurrentQuote(
        symbol=quote.symbol,
        price=normalized_price,
        currency=normalized_currency,
        price_basis=price_basis,
        observed_at=quote.quote_time,
        collected_at=collected_at,
        source_label=source_label.strip(),
        data_mode=quote.data_mode,
        provider_status=normalized_provider_status,
        freshness_status=freshness_status,
        session_state=session_state,
        session_complete=session_complete,
        retention_classification=retention_classification,
        display_rights_classification=display_rights_classification,
    )


def freeze_current_quote_once(
    acquire: Callable[[], StockQuoteSnapshot],
    **normalize_kwargs: object,
) -> FrozenCurrentQuote:
    """Acquire and normalize one quote for one review construction.

    The acquisition callback is intentionally invoked exactly once.  Readback
    callers receive the frozen value instead of calling this boundary again.
    """

    quote = acquire()
    if not isinstance(quote, StockQuoteSnapshot):
        raise ValueError("quote acquisition did not return a stock quote snapshot")
    return normalize_frozen_current_quote(quote, **normalize_kwargs)


def select_review_quote(
    *,
    live_quote: FrozenCurrentQuote | None,
    previous_completed_close: FrozenCurrentQuote | None,
) -> FrozenCurrentQuote | None:
    """Choose the review price without inferring or refreshing either fact.

    Only an explicitly open-session quote is eligible for the trading-session
    branch.  Pre-market, after-hours, completed-session, and unknown states use
    the separately frozen prior completed close.  A supplied fallback must
    carry completed-session semantics; otherwise selection fails closed.
    """

    if previous_completed_close is not None and (
        previous_completed_close.session_state != "completed_session"
        or not previous_completed_close.session_complete
    ):
        raise ValueError("previous close must be a completed frozen session")
    if live_quote is not None and live_quote.session_state == "open_session":
        return live_quote
    return previous_completed_close


def select_review_quote_for_evidence(
    inputs: FrozenReviewQuoteInputs,
    *,
    expected_symbol: str | None,
) -> FrozenCurrentQuote | None:
    """Select one frozen review quote only for the validated review instrument."""

    try:
        normalized_expected_symbol = (expected_symbol or "").strip().upper()
        if not normalized_expected_symbol:
            return None
        for candidate in (inputs.live_quote, inputs.previous_completed_close):
            if candidate is not None and (
                not isinstance(candidate.symbol, str)
                or candidate.symbol.strip().upper() != normalized_expected_symbol
            ):
                return None
        return select_review_quote(
            live_quote=inputs.live_quote,
            previous_completed_close=inputs.previous_completed_close,
        )
    except ValueError:
        return None


def frozen_current_quote_payload(quote: FrozenCurrentQuote) -> dict[str, object]:
    """Return the normalized saved shape without exposing provider-only fields."""

    return {
        "symbol": quote.symbol,
        "price": format(quote.price, "f"),
        "currency": quote.currency,
        "price_basis": quote.price_basis,
        "observed_at": quote.observed_at,
        "collected_at": quote.collected_at,
        "source_label": quote.source_label,
        "data_mode": quote.data_mode,
        "provider_status": quote.provider_status,
        "freshness_status": quote.freshness_status,
        "session_state": quote.session_state,
        "session_complete": quote.session_complete,
        "retention_classification": quote.retention_classification,
        "display_rights_classification": quote.display_rights_classification,
    }


def frozen_quote_tool_payload(quote: FrozenCurrentQuote) -> dict[str, str | bool]:
    """Return the safe, closed metadata subset supplied to Agent Team tools."""

    price = quote.price if isinstance(quote.price, str) else format(quote.price, "f")
    return {
        "price": price,
        "currency": quote.currency,
        "price_basis": quote.price_basis,
        "observed_at": quote.observed_at.isoformat() if quote.observed_at is not None else "",
        "collected_at": quote.collected_at.isoformat(),
        "session_state": quote.session_state,
        "session_complete": quote.session_complete,
        "freshness_status": quote.freshness_status,
    }


def classify_bar_completion(
    *,
    bar_date: date,
    collected_at: datetime,
    calendar: ExchangeSessionCalendar,
) -> BarCompletionStatus:
    """Classify a daily row using an explicit exchange close, not its date."""

    session = calendar.session_for(bar_date)
    if not session.is_trading_day or session.closes_at is None:
        return "unknown"
    if collected_at.astimezone(UTC) >= session.closes_at.astimezone(UTC):
        return "completed_session"
    if bar_date == collected_at.astimezone(NYSE_TZ).date():
        return "partial_session"
    return "unknown"


def compare_frozen_quote_to_eod(
    quote: FrozenCurrentQuote,
    *,
    eod_price: Decimal,
    eod_currency: str | None,
    eod_price_basis: PriceBasis | None,
    eod_date: date,
) -> QuoteEodRelationship | None:
    """Return a relationship only when basis, currency, and dates are safe."""

    if eod_currency is None or eod_price_basis is None:
        return None
    if quote.currency != eod_currency.strip().upper() or quote.price_basis != eod_price_basis:
        return None
    if quote.observed_at is not None and _as_utc_date(quote.observed_at) == eod_date:
        return None
    if quote.price > eod_price:
        return "above"
    if quote.price < eod_price:
        return "below"
    return "equal"


def _quote_freshness_status(
    *,
    observed_at: datetime | None,
    collected_at: datetime,
    now: datetime,
    data_mode: DataMode,
) -> QuoteFreshnessStatus:
    if observed_at is None:
        return "unknown"
    age = max(timedelta(0), now - observed_at)
    if age > _QUOTE_FRESHNESS_MAX_AGE:
        return "outdated"
    return "fresh"


def _as_utc_date(value: datetime) -> date:
    return value.astimezone(UTC).date() if value.tzinfo is not None else value.date()


def _positive_decimal(value: Decimal | str | int | float) -> Decimal:
    try:
        normalized = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("quote price must be numeric") from exc
    if not normalized.is_finite() or normalized <= 0:
        raise ValueError("quote price must be positive and finite")
    return normalized


def _nyse_holidays(year: int) -> frozenset[date]:
    return frozenset(
        {
            _observed_fixed_holiday(year, 1, 1),
            _nth_weekday(year, 1, 0, 3),  # Martin Luther King Jr. Day
            _nth_weekday(year, 2, 0, 3),  # Washington's Birthday
            _good_friday(year),
            _last_weekday(year, 5, 0),  # Memorial Day
            _observed_fixed_holiday(year, 6, 19),
            _observed_fixed_holiday(year, 7, 4),
            _nth_weekday(year, 9, 0, 1),  # Labor Day
            _nth_weekday(year, 11, 3, 4),  # Thanksgiving
            _observed_fixed_holiday(year, 12, 25),
        }
    )


def _nyse_early_close_dates(year: int) -> frozenset[date]:
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    return frozenset(
        {
            thanksgiving + timedelta(days=1),
            _observed_fixed_holiday(year, 12, 24),
            _pre_independence_close(year),
        }
    ) - _nyse_holidays(year)


def _observed_fixed_holiday(year: int, month: int, day: int) -> date:
    holiday = date(year, month, day)
    if holiday.weekday() == 5:
        return holiday - timedelta(days=1)
    if holiday.weekday() == 6:
        return holiday + timedelta(days=1)
    return holiday


def _pre_independence_close(year: int) -> date:
    july_fourth = date(year, 7, 4)
    if july_fourth.weekday() == 5:
        return july_fourth - timedelta(days=1)
    if july_fourth.weekday() == 6:
        return july_fourth - timedelta(days=2)
    return july_fourth - timedelta(days=1)


def _nth_weekday(year: int, month: int, weekday: int, occurrence: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (occurrence - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    next_month = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    candidate = next_month - timedelta(days=1)
    return candidate - timedelta(days=(candidate.weekday() - weekday) % 7)


def _good_friday(year: int) -> date:
    # Anonymous Gregorian Easter calculation, then subtract two days.
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day) - timedelta(days=2)
