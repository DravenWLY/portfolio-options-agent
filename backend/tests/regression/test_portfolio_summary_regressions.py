from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.cash_balance import CashBalance
from app.models.option_contract import OptionContract
from app.models.option_position import OptionPosition
from app.models.stock_position import StockPosition
from app.models.user import User
from app.services.portfolio.summary import get_portfolio_summary


pytestmark = [pytest.mark.regression, pytest.mark.db]


def _create_account(db_session: Session) -> Account:
    user = User(display_name="Regression Owner")
    db_session.add(user)
    db_session.flush()

    account = Account(
        user_id=user.id,
        broker_name="Demo Broker",
        account_type="taxable_individual",
        display_name="Regression Account",
    )
    db_session.add(account)
    db_session.flush()

    db_session.add(
        CashBalance(
            account_id=account.id,
            total_cash=Decimal("10000.00"),
            reserved_collateral_cash=Decimal("0.00"),
            free_cash=Decimal("10000.00"),
            premium_income_cash=Decimal("0.00"),
            dca_cash=Decimal("0.00"),
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
        )
    )
    db_session.flush()
    return account


def _create_contract(db_session: Session, occ_symbol: str, option_type: str = "put") -> OptionContract:
    contract = OptionContract(
        occ_symbol=occ_symbol,
        underlying_symbol=occ_symbol[:3].strip() or "VOO",
        expiration_date=date(2026, 1, 16),
        strike=Decimal("400.0000"),
        option_type=option_type,
    )
    db_session.add(contract)
    db_session.flush()
    return contract


def test_repeated_stock_snapshots_do_not_double_count(db_session: Session) -> None:
    account = _create_account(db_session)
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("10"),
                market_value=Decimal("4400.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=datetime(2026, 5, 14, 14, 0, tzinfo=UTC),
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("10"),
                market_value=Decimal("4500.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_position_count == 1
    assert summary.stock_market_value == Decimal("4500.00")
    assert summary.total_internal_value == Decimal("14500.00")
    assert summary.data_freshness_statuses == ["fresh"]


def test_repeated_option_snapshots_do_not_double_count(db_session: Session) -> None:
    account = _create_account(db_session)
    contract = _create_contract(db_session, "VOO260116P00400000")
    db_session.add_all(
        [
            OptionPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=Decimal("300.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=datetime(2026, 5, 14, 14, 0, tzinfo=UTC),
            ),
            OptionPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=Decimal("210.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.option_position_count == 1
    assert summary.short_option_position_count == 1
    assert summary.option_market_value == Decimal("-210.00")
    assert summary.total_internal_value == Decimal("9790.00")
    assert summary.data_freshness_statuses == ["fresh"]


def test_long_and_short_options_use_position_side_signs(db_session: Session) -> None:
    account = _create_account(db_session)
    long_contract = _create_contract(db_session, "QQQ260116C00450000", option_type="call")
    short_contract = _create_contract(db_session, "VOO260116P00400000", option_type="put")
    db_session.add_all(
        [
            OptionPosition(
                account_id=account.id,
                option_contract_id=long_contract.id,
                position_side="long",
                quantity=Decimal("1"),
                market_value=Decimal("125.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
            OptionPosition(
                account_id=account.id,
                option_contract_id=short_contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=Decimal("210.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.option_position_count == 2
    assert summary.long_option_position_count == 1
    assert summary.short_option_position_count == 1
    assert summary.option_market_value == Decimal("-85.00")
    assert summary.total_internal_value == Decimal("9915.00")


def test_latest_snapshot_as_of_fields_use_latest_per_position_key(db_session: Session) -> None:
    account = _create_account(db_session)
    contract = _create_contract(db_session, "VOO260116P00400000")
    earlier = datetime(2026, 5, 14, 14, 0, tzinfo=UTC)
    later = datetime(2026, 5, 14, 16, 0, tzinfo=UTC)
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("10"),
                market_value=Decimal("4400.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=earlier,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("10"),
                market_value=Decimal("4600.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=later,
            ),
            OptionPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=Decimal("300.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=earlier,
            ),
            OptionPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=Decimal("200.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=later,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.cash_as_of == datetime(2026, 5, 14, 15, 0, tzinfo=UTC)
    assert summary.stock_positions_as_of == later
    assert summary.option_positions_as_of == later
    assert summary.latest_snapshot_as_of == later
    assert summary.stock_position_count == 1
    assert summary.option_position_count == 1
    assert summary.stock_market_value == Decimal("4600.00")
    assert summary.option_market_value == Decimal("-200.00")


def test_missing_market_values_count_positions_and_emit_warning(db_session: Session) -> None:
    account = _create_account(db_session)
    contract = _create_contract(db_session, "VOO260116P00400000")
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("10"),
                market_value=None,
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
            OptionPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                position_side="short",
                quantity=Decimal("1"),
                market_value=None,
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=datetime(2026, 5, 14, 15, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_position_count == 1
    assert summary.stock_market_value == Decimal("0")
    assert summary.option_position_count == 1
    assert summary.short_option_position_count == 1
    assert summary.option_market_value == Decimal("0")
    assert [warning.code for warning in summary.broker_data_warnings] == ["broker_data_market_value_missing"]


def test_portfolio_summary_ignores_legacy_option_rows_in_stock_table(db_session: Session) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 14, 15, 30, tzinfo=UTC)
    db_session.add_all(
        [
            CashBalance(
                account_id=account.id,
                total_cash=Decimal("10000.00"),
                reserved_collateral_cash=Decimal("0.00"),
                free_cash=Decimal("10000.00"),
                premium_income_cash=Decimal("0.00"),
                dca_cash=Decimal("0.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                quantity=Decimal("10"),
                market_value=Decimal("4500.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="HOOD 85 CALL",
                asset_type="option",
                quantity=Decimal("-1"),
                market_value=Decimal("-290.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_position_count == 1
    assert summary.stock_market_value == Decimal("4500.00")
    assert summary.total_internal_value == Decimal("14500.00")


def test_portfolio_summary_excludes_fidelity_cash_sweep_from_stock_book_value(
    db_session: Session,
) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 17, 18, 41, tzinfo=UTC)
    db_session.add_all(
        [
            CashBalance(
                account_id=account.id,
                total_cash=Decimal("43586.25"),
                reserved_collateral_cash=Decimal("0.00"),
                free_cash=Decimal("43586.25"),
                premium_income_cash=Decimal("0.00"),
                dca_cash=Decimal("0.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="SPAXX",
                asset_type="open_ended_fund",
                quantity=Decimal("43586.25"),
                market_value=Decimal("43586.25"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="FZFXX",
                asset_type="open_ended_fund",
                quantity=Decimal("125.00"),
                market_value=Decimal("125.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VMFXX",
                asset_type="mutual_fund",
                quantity=Decimal("200.00"),
                market_value=Decimal("200.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("67"),
                market_value=Decimal("45522.48"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.total_cash == Decimal("43586.25")
    assert summary.stock_position_count == 1
    assert summary.stock_market_value == Decimal("45522.48")
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_ambiguous_cash_holding"


def test_portfolio_summary_preserves_ordinary_fund_values_in_account_total(db_session: Session) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 17, 18, 41, tzinfo=UTC)
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="FZFXX",
                asset_type="open_ended_fund",
                account_cash_role="ordinary_holding",
                quantity=Decimal("125"),
                market_value=Decimal("125.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VMFXX",
                asset_type="mutual_fund",
                account_cash_role="ordinary_holding",
                quantity=Decimal("200"),
                market_value=Decimal("200.00"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("67"),
                market_value=Decimal("45522.48"),
                source="snaptrade",
                data_freshness_status="cached",
                as_of=now,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_market_value == Decimal("45522.48")
    assert summary.other_holding_position_count == 2
    assert summary.other_holding_market_value == Decimal("325.00")
    assert summary.total_internal_value == Decimal("55847.48")


def test_portfolio_summary_excludes_explicit_cash_equivalent_from_holdings_side(db_session: Session) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 17, 18, 41, tzinfo=UTC)
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="SPAXX",
                asset_type="open_ended_fund",
                quantity=Decimal("100"),
                market_value=Decimal("100.00"),
                included_in_cash_balance=True,
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("1"),
                market_value=Decimal("50.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=now,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_market_value == Decimal("50.00")
    assert summary.other_holding_position_count == 0
    assert summary.total_internal_value == Decimal("10050.00")


def test_portfolio_summary_withholds_true_cash_equivalent_non_money_market_row(db_session: Session) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 17, 18, 41, tzinfo=UTC)
    db_session.add(
        StockPosition(
            account_id=account.id,
            symbol="VOO",
            asset_type="etf",
            quantity=Decimal("1"),
            market_value=Decimal("50.00"),
            included_in_cash_balance=True,
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=now,
        )
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_market_value == Decimal("50.00")
    assert summary.stock_position_count == 1
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_ambiguous_cash_holding"


def test_portfolio_summary_counts_explicitly_non_cash_equivalent_fund_once(db_session: Session) -> None:
    account = _create_account(db_session)
    now = datetime(2026, 5, 17, 18, 41, tzinfo=UTC)
    db_session.add_all(
        [
            StockPosition(
                account_id=account.id,
                symbol="SPAXX",
                asset_type="open_ended_fund",
                account_cash_role="ordinary_holding",
                quantity=Decimal("100"),
                market_value=Decimal("100.00"),
                included_in_cash_balance=False,
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=now,
            ),
            StockPosition(
                account_id=account.id,
                symbol="VOO",
                asset_type="etf",
                quantity=Decimal("1"),
                market_value=Decimal("50.00"),
                source="snaptrade",
                data_freshness_status="fresh",
                as_of=now,
            ),
        ]
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.other_holding_position_count == 1
    assert summary.other_holding_market_value == Decimal("100.00")
    assert summary.total_internal_value == Decimal("10150.00")


def test_portfolio_summary_withholds_unflagged_cash_like_position(db_session: Session) -> None:
    account = _create_account(db_session)
    db_session.add(
        StockPosition(
            account_id=account.id,
            symbol="SPAXX",
            asset_type="open_ended_fund",
            quantity=Decimal("100"),
            market_value=Decimal("100.00"),
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=datetime(2026, 5, 17, 18, 41, tzinfo=UTC),
        )
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_ambiguous_cash_holding"


def test_portfolio_summary_withholds_total_when_stock_value_is_missing(db_session: Session) -> None:
    account = _create_account(db_session)
    db_session.add(
        StockPosition(
            account_id=account.id,
            symbol="VOO",
            asset_type="etf",
            quantity=Decimal("10"),
            market_value=None,
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=datetime(2026, 5, 17, 18, 41, tzinfo=UTC),
        )
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.stock_market_value == Decimal("0")
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_missing_holding_value"


def test_portfolio_summary_does_not_count_unresolved_core_as_other_holding(db_session: Session) -> None:
    account = _create_account(db_session)
    db_session.add(
        StockPosition(
            account_id=account.id,
            symbol="SPAXX",
            asset_type="open_ended_fund",
            instrument_category="money_market_fund",
            account_cash_role="core_cash",
            account_cash_role_basis="provider_core_marker",
            quantity=Decimal("100"),
            market_value=Decimal("100.00"),
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=datetime(2026, 5, 17, 18, 41, tzinfo=UTC),
        )
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_ambiguous_cash_holding"
    assert summary.other_holding_position_count == 0


def test_portfolio_summary_withholds_total_when_option_value_is_missing(db_session: Session) -> None:
    account = _create_account(db_session)
    contract = _create_contract(db_session, "VOO260116P00400000")
    db_session.add(
        OptionPosition(
            account_id=account.id,
            option_contract_id=contract.id,
            position_side="short",
            quantity=Decimal("1"),
            market_value=None,
            source="snaptrade",
            data_freshness_status="fresh",
            as_of=datetime(2026, 5, 17, 18, 41, tzinfo=UTC),
        )
    )
    db_session.commit()

    summary = get_portfolio_summary(db_session, account.id)

    assert summary is not None
    assert summary.option_market_value == Decimal("0")
    assert summary.total_internal_value is None
    assert summary.total_value_status == "unavailable_missing_holding_value"
