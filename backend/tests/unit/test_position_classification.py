from types import SimpleNamespace

import pytest

from app.services.portfolio.position_classification import (
    UNCONFIRMED_MONEY_MARKET_DISCLOSURE,
    classify_position,
    is_cash_equivalent_accounting_ambiguous,
    is_position_included_in_cash_balance,
    is_unconfirmed_cash_like_accounting_ambiguous,
    normalize_cash_balance_relationship,
)


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("symbol", "expected_category"),
    (("SPAXX", "money_market_fund"), ("FZFXX", "money_market_fund"), ("FCASH", "cash_program")),
)
def test_known_cash_instrument_catalogue_does_not_assign_account_role(
    symbol: str,
    expected_category: str,
) -> None:
    classification = classify_position(symbol=symbol, asset_type="etf")

    assert classification.instrument_category == expected_category
    assert classification.account_cash_role == "unconfirmed"
    assert classification.account_cash_role_basis is None
    assert not classification.is_stock_etf


def test_core_cash_requires_an_explicit_approved_basis() -> None:
    without_basis = classify_position(
        symbol="SPAXX",
        asset_type="open_ended_fund",
        account_cash_role="core_cash",
    )
    with_basis = classify_position(
        symbol="SPAXX",
        asset_type="open_ended_fund",
        account_cash_role="core_cash",
        account_cash_role_basis="provider_core_marker",
    )

    assert without_basis.account_cash_role == "unconfirmed"
    assert with_basis.account_cash_role == "core_cash"
    assert with_basis.account_cash_role_basis == "provider_core_marker"


@pytest.mark.parametrize(
    ("asset_type", "expected_category"),
    (
        ("stock", "stock"),
        ("equity", "stock"),
        ("etf", "etf"),
        ("open_ended_fund", "mutual_fund"),
        ("mutual_fund", "mutual_fund"),
        ("cash_equivalent", "cash_program"),
        ("not-a-reviewed-type", "unknown"),
    ),
)
def test_provider_security_types_are_canonicalized_without_role_inference(
    asset_type: str,
    expected_category: str,
) -> None:
    classification = classify_position(symbol="SYNTH", asset_type=asset_type)

    assert classification.instrument_category == expected_category
    assert classification.account_cash_role == "unconfirmed"


def test_malformed_or_conflicting_role_data_fails_closed() -> None:
    malformed = classify_position(
        symbol="SPAXX",
        asset_type="open_ended_fund",
        account_cash_role="core_cash",
        account_cash_role_basis="not-reviewed",
    )
    conflicting = classify_position(
        symbol="SPAXX",
        asset_type="open_ended_fund",
        account_cash_role="ordinary_holding",
        account_cash_role_basis="provider_core_marker",
    )
    invalid_category_core = classify_position(
        symbol="SYNTH",
        asset_type="stock",
        instrument_category="stock",
        account_cash_role="core_cash",
        account_cash_role_basis="provider_core_marker",
    )
    malformed_category = classify_position(
        symbol="SYNTH",
        asset_type="stock",
        instrument_category="not-reviewed",
    )

    assert malformed.account_cash_role == "unconfirmed"
    assert conflicting.account_cash_role == "unconfirmed"
    assert invalid_category_core.account_cash_role == "unconfirmed"
    assert malformed_category.instrument_category == "unknown"
    assert malformed_category.account_cash_role == "unconfirmed"


def test_cash_balance_relationship_is_closed_and_fail_closed() -> None:
    assert normalize_cash_balance_relationship("includes_core_cash") == "includes_core_cash"
    assert normalize_cash_balance_relationship("excludes_core_cash") == "excludes_core_cash"
    assert normalize_cash_balance_relationship("provider_amounts_match") == "unknown"
    assert UNCONFIRMED_MONEY_MARKET_DISCLOSURE == (
        "The broker data does not confirm whether this is the account's automatic core position. "
        "It is not included in confirmed cash or stock/ETF exposure."
    )


@pytest.mark.parametrize(
    ("relationship", "expected_ambiguous"),
    (("unknown", True), ("includes_core_cash", True), ("excludes_core_cash", True)),
)
def test_unconfirmed_cash_like_accounting_requires_explicit_position_carrier(
    relationship: str,
    expected_ambiguous: bool,
) -> None:
    classification = classify_position(symbol="SPAXX", asset_type="open_ended_fund")

    assert is_unconfirmed_cash_like_accounting_ambiguous(classification, relationship) is expected_ambiguous


def test_explicit_position_carrier_resolves_unconfirmed_cash_like_accounting() -> None:
    classification = classify_position(symbol="SPAXX", asset_type="open_ended_fund")

    assert (
        is_unconfirmed_cash_like_accounting_ambiguous(
            classification,
            "unknown",
            included_in_cash_balance=False,
        )
        is False
    )
    assert (
        is_unconfirmed_cash_like_accounting_ambiguous(
            classification,
            "unknown",
            included_in_cash_balance=True,
        )
        is False
    )


def test_true_cash_equivalent_assertion_on_non_money_market_fails_closed() -> None:
    classification = classify_position(symbol="VOO", asset_type="etf")
    position = SimpleNamespace(symbol="VOO", asset_type="etf", included_in_cash_balance=True)
    money_market_position = SimpleNamespace(
        symbol="SPAXX",
        asset_type="open_ended_fund",
        included_in_cash_balance=True,
    )

    assert is_cash_equivalent_accounting_ambiguous(classification, True) is True
    assert is_position_included_in_cash_balance(position, classification=classification) is False
    assert is_cash_equivalent_accounting_ambiguous(
        classify_position(symbol="SPAXX", asset_type="open_ended_fund"),
        True,
    ) is False
    assert is_position_included_in_cash_balance(money_market_position) is True
