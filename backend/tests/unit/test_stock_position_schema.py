from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.stock_position import StockPositionCreate, StockPositionRead


pytestmark = pytest.mark.unit


def test_stock_position_create_normalizes_symbol_and_defaults_source() -> None:
    payload = StockPositionCreate(symbol=" voo ", asset_type="etf", quantity=Decimal("12.5"))

    assert payload.symbol == "VOO"
    assert payload.asset_type == "etf"
    assert payload.quantity == Decimal("12.5")
    assert payload.source == "manual"
    assert payload.data_freshness_status == "unknown"


def test_stock_position_create_accepts_snaptrade_metadata() -> None:
    payload = StockPositionCreate(
        symbol="QQQ",
        asset_type="etf",
        quantity=Decimal("5"),
        market_price=Decimal("420.1234"),
        market_value=Decimal("2100.62"),
        source="snaptrade",
        source_ref="provider_position_demo",
        data_freshness_status="cached",
        raw_provider_payload={"provider_position_id": "demo_position"},
    )

    assert payload.source == "snaptrade"
    assert payload.source_ref == "provider_position_demo"
    assert payload.raw_provider_payload == {"provider_position_id": "demo_position"}


def test_stock_position_create_rejects_negative_quantity() -> None:
    with pytest.raises(ValidationError):
        StockPositionCreate(symbol="VOO", quantity=Decimal("-1"))


def test_stock_position_create_rejects_unsupported_source() -> None:
    with pytest.raises(ValidationError):
        StockPositionCreate(symbol="VOO", quantity=Decimal("1"), source="broker_secret")


def test_historical_stock_position_read_defaults_to_unconfirmed_classification() -> None:
    timestamp = datetime(2026, 8, 10, tzinfo=UTC)
    read = StockPositionRead.model_validate(
        {
            "id": uuid4(),
            "account_id": uuid4(),
            "symbol": "SPAXX",
            "asset_type": "open_ended_fund",
            "quantity": Decimal("1"),
            "cost_basis": None,
            "market_price": None,
            "market_value": Decimal("1"),
            "source": "snaptrade",
            "source_ref": None,
            "data_freshness_status": "cached",
            "raw_provider_payload": None,
            "as_of": timestamp,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
    )

    assert "instrument_category" not in read.model_dump()
    assert "account_cash_role" not in read.model_dump()
    assert "account_cash_role_basis" not in read.model_dump()


def test_public_stock_position_serialization_strips_classification_carriers() -> None:
    timestamp = datetime(2026, 8, 10, tzinfo=UTC)
    source = SimpleNamespace(
        id=uuid4(),
        account_id=uuid4(),
        symbol="SPAXX",
        asset_type="open_ended_fund",
        quantity=Decimal("1"),
        cost_basis=None,
        market_price=None,
        market_value=Decimal("1"),
        source="snaptrade",
        source_ref=None,
        data_freshness_status="cached",
        raw_provider_payload=None,
        as_of=timestamp,
        created_at=timestamp,
        updated_at=timestamp,
        instrument_category="money_market_fund",
        account_cash_role="core_cash",
        account_cash_role_basis="provider_core_marker",
    )

    payload = StockPositionRead.model_validate(source)

    serialized = payload.model_dump()
    assert "instrument_category" not in serialized
    assert "account_cash_role" not in serialized
    assert "account_cash_role_basis" not in serialized
