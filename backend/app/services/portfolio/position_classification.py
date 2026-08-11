"""Shared deterministic classification for normalized portfolio positions.

Instrument kind and account cash role are intentionally separate.  In
particular, a Fidelity money-market ticker identifies an instrument category,
not whether that account is using the instrument as its automatic core.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


InstrumentCategory = Literal[
    "stock",
    "etf",
    "money_market_fund",
    "mutual_fund",
    "cash_program",
    "other",
    "unknown",
]
AccountCashRole = Literal["core_cash", "ordinary_holding", "unconfirmed"]
AccountCashRoleBasis = Literal[
    "provider_core_marker",
    "provider_account_core_selection",
    "provider_cash_lane",
]
CashBalanceRelationship = Literal["includes_core_cash", "excludes_core_cash", "unknown"]

INSTRUMENT_CATEGORIES: tuple[InstrumentCategory, ...] = (
    "stock",
    "etf",
    "money_market_fund",
    "mutual_fund",
    "cash_program",
    "other",
    "unknown",
)
ACCOUNT_CASH_ROLES: tuple[AccountCashRole, ...] = ("core_cash", "ordinary_holding", "unconfirmed")
ACCOUNT_CASH_ROLE_BASES: tuple[AccountCashRoleBasis, ...] = (
    "provider_core_marker",
    "provider_account_core_selection",
    "provider_cash_lane",
)
CASH_BALANCE_RELATIONSHIPS: tuple[CashBalanceRelationship, ...] = (
    "includes_core_cash",
    "excludes_core_cash",
    "unknown",
)

# This catalogue is intentionally instrument-only.  It must never set
# account_cash_role or account_cash_role_basis.
KNOWN_INSTRUMENT_CATEGORIES: dict[str, InstrumentCategory] = {
    "SPAXX": "money_market_fund",
    "FZFXX": "money_market_fund",
    "FCASH": "cash_program",
}

UNCONFIRMED_MONEY_MARKET_DISCLOSURE = (
    "The broker data does not confirm whether this is the account's automatic core position. "
    "It is not included in confirmed cash or stock/ETF exposure."
)
ORDINARY_OTHER_HOLDING_DISCLOSURE = "This holding is not included in confirmed cash or stock/ETF exposure."
CONFIRMED_CORE_CASH_DISCLOSURE = "The broker confirmed this as the account's automatic core position."
UNRESOLVED_CORE_CASH_DISCLOSURE = "The reviewed cash snapshot could not reconcile this core position exactly."


@dataclass(frozen=True)
class PositionClassification:
    instrument_category: InstrumentCategory
    account_cash_role: AccountCashRole
    account_cash_role_basis: AccountCashRoleBasis | None

    @property
    def is_stock_etf(self) -> bool:
        return self.instrument_category in {"stock", "etf"}

    @property
    def is_core_cash(self) -> bool:
        return self.account_cash_role == "core_cash"

    @property
    def is_money_market_or_cash_program(self) -> bool:
        return self.instrument_category in {"money_market_fund", "cash_program"}

    @property
    def is_unconfirmed_money_market(self) -> bool:
        return self.is_money_market_or_cash_program and self.account_cash_role == "unconfirmed"


def classify_position(
    *,
    symbol: str | None,
    asset_type: str | None,
    instrument_category: str | None = None,
    account_cash_role: str | None = None,
    account_cash_role_basis: str | None = None,
) -> PositionClassification:
    category = _canonical_instrument_category(
        symbol=symbol,
        asset_type=asset_type,
        instrument_category=instrument_category,
    )
    role, basis = _canonical_cash_role(
        category=category,
        account_cash_role=account_cash_role,
        account_cash_role_basis=account_cash_role_basis,
    )
    return PositionClassification(
        instrument_category=category,
        account_cash_role=role,
        account_cash_role_basis=basis,
    )


def classify_position_record(position: object) -> PositionClassification:
    """Classify an ORM/read-model position without exposing its raw fields."""

    return classify_position(
        symbol=getattr(position, "symbol", None),
        asset_type=getattr(position, "asset_type", None),
        instrument_category=getattr(position, "instrument_category", None),
        account_cash_role=getattr(position, "account_cash_role", None),
        account_cash_role_basis=getattr(position, "account_cash_role_basis", None),
    )


def normalize_cash_balance_relationship(value: str | None) -> CashBalanceRelationship:
    if value in CASH_BALANCE_RELATIONSHIPS:
        return value
    return "unknown"


def is_unconfirmed_cash_like_accounting_ambiguous(
    classification: PositionClassification,
    cash_balance_relationship: str | None,
    *,
    included_in_cash_balance: bool | None = None,
) -> bool:
    """Return whether a cash-like row cannot be counted exactly once.

    A nullable position-level cash-equivalent flag does not establish whether
    the row is already represented by broker cash.  Only an explicit false
    assertion is safe to count as an ordinary holding; an explicit true
    assertion is counted through cash and excluded from holdings.
    """

    if not classification.is_unconfirmed_money_market:
        return False
    if included_in_cash_balance is not None:
        return False
    return True


def is_cash_equivalent_accounting_ambiguous(
    classification: PositionClassification,
    included_in_cash_balance: bool | None,
) -> bool:
    """Return whether a cash-equivalent assertion is outside its reviewed scope."""

    return included_in_cash_balance is True and classification.instrument_category != "money_market_fund"


def is_position_included_in_cash_balance(
    position: object,
    *,
    classification: PositionClassification | None = None,
) -> bool:
    """Return a scoped provider cash-equivalent assertion for bucket exclusion."""

    if getattr(position, "included_in_cash_balance", None) is not True:
        return False
    resolved = classification or classify_position_record(position)
    return resolved.instrument_category == "money_market_fund"


def _canonical_instrument_category(
    *,
    symbol: str | None,
    asset_type: str | None,
    instrument_category: str | None,
) -> InstrumentCategory:
    normalized_symbol = _normalize_token(symbol)
    catalog_category = KNOWN_INSTRUMENT_CATEGORIES.get(normalized_symbol.upper())
    if catalog_category is not None:
        return catalog_category

    normalized_category = _normalize_token(instrument_category) if instrument_category is not None else ""
    if normalized_category in INSTRUMENT_CATEGORIES and normalized_category != "unknown":
        return normalized_category  # type: ignore[return-value]
    if instrument_category is not None and normalized_category not in {"", "unknown"}:
        return "unknown"

    normalized_asset_type = _normalize_token(asset_type)
    if normalized_asset_type in {"stock", "equity", "common_stock", "common_shares"}:
        return "stock"
    if normalized_asset_type in {"etf", "exchange_traded_fund", "exchange_traded_product"}:
        return "etf"
    if normalized_asset_type in {"money_market", "money_market_fund"}:
        return "money_market_fund"
    if normalized_asset_type in {"mutual_fund", "fund", "open_ended_fund", "closed_ended_fund"}:
        return "mutual_fund"
    if normalized_asset_type in {"cash", "cash_balance", "cash_equivalent", "cash_program", "sweep"}:
        return "cash_program"
    if normalized_asset_type in {"other", "option", "derivative", "bond", "fixed_income"}:
        return "other"
    return "unknown"


def _canonical_cash_role(
    *,
    category: InstrumentCategory,
    account_cash_role: str | None,
    account_cash_role_basis: str | None,
) -> tuple[AccountCashRole, AccountCashRoleBasis | None]:
    if account_cash_role == "ordinary_holding" and account_cash_role_basis is None:
        return "ordinary_holding", None
    if account_cash_role == "core_cash" and account_cash_role_basis in ACCOUNT_CASH_ROLE_BASES:
        if category in {"money_market_fund", "cash_program"}:
            return "core_cash", account_cash_role_basis
    return "unconfirmed", None


def _normalize_token(value: str | None) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
