from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.cash_balance import CashBalanceCreate, CashBalanceRead


pytestmark = pytest.mark.unit


def test_cash_balance_create_accepts_synthetic_cash_categories() -> None:
    payload = CashBalanceCreate(
        total_cash=Decimal("10000.00"),
        reserved_collateral_cash=Decimal("2500.00"),
        free_cash=Decimal("6000.00"),
        premium_income_cash=Decimal("750.00"),
        dca_cash=Decimal("750.00"),
    )

    assert payload.total_cash == Decimal("10000.00")
    assert payload.reserved_collateral_cash == Decimal("2500.00")
    assert payload.source == "manual"
    assert payload.source_ref is None
    assert payload.data_freshness_status == "unknown"
    assert payload.as_of is not None


def test_cash_balance_create_rejects_negative_cash() -> None:
    with pytest.raises(ValidationError):
        CashBalanceCreate(total_cash=Decimal("-1.00"), free_cash=Decimal("0.00"))


def test_cash_balance_create_accepts_snaptrade_provenance() -> None:
    payload = CashBalanceCreate(
        total_cash=Decimal("10000.00"),
        free_cash=Decimal("10000.00"),
        source="snaptrade",
        source_ref="sync_run_demo",
        data_freshness_status="fresh",
    )

    assert payload.source == "snaptrade"
    assert payload.source_ref == "sync_run_demo"
    assert payload.data_freshness_status == "fresh"


def test_cash_balance_create_rejects_unsupported_source() -> None:
    with pytest.raises(ValidationError):
        CashBalanceCreate(total_cash=Decimal("10000.00"), free_cash=Decimal("10000.00"), source="broker_secret")


def test_public_cash_balance_create_rejects_backend_relationship_carrier() -> None:
    with pytest.raises(ValidationError):
        CashBalanceCreate(
            total_cash=Decimal("100.00"),
            free_cash=Decimal("100.00"),
            cash_balance_relationship="excludes_core_cash",
        )


def test_historical_cash_balance_read_defaults_to_unknown_relationship() -> None:
    timestamp = datetime(2026, 8, 10, tzinfo=UTC)
    read = CashBalanceRead.model_validate(
        {
            "total_cash": Decimal("100.00"),
            "reserved_collateral_cash": Decimal("0.00"),
            "free_cash": Decimal("100.00"),
            "premium_income_cash": Decimal("0.00"),
            "dca_cash": Decimal("0.00"),
            "source": "snaptrade",
            "source_ref": None,
            "data_freshness_status": "cached",
            "as_of": timestamp,
            "id": uuid4(),
            "account_id": uuid4(),
            "created_at": timestamp,
        }
    )

    assert "cash_balance_relationship" not in read.model_dump()


def test_public_cash_balance_serialization_strips_internal_relationship() -> None:
    timestamp = datetime(2026, 8, 10, tzinfo=UTC)
    source = SimpleNamespace(
        total_cash=Decimal("100.00"),
        reserved_collateral_cash=Decimal("0.00"),
        free_cash=Decimal("100.00"),
        premium_income_cash=Decimal("0.00"),
        dca_cash=Decimal("0.00"),
        source="snaptrade",
        source_ref=None,
        data_freshness_status="cached",
        as_of=timestamp,
        id=uuid4(),
        account_id=uuid4(),
        created_at=timestamp,
        cash_balance_relationship="excludes_core_cash",
    )

    payload = CashBalanceRead.model_validate(source)

    assert "cash_balance_relationship" not in payload.model_dump()
