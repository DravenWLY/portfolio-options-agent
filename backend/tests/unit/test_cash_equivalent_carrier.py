from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.schemas.stock_position import StockPositionRead
from app.services.broker_import.providers.snaptrade_models import SnapTradePositionResponse
from app.services.broker_import.providers.snaptrade_sdk_client import SnapTradeSDKClient


pytestmark = pytest.mark.unit

_NOW = datetime(2026, 8, 10, 15, 0, tzinfo=UTC)


def _position_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "provider_account_id": "synthetic-account",
        "symbol": "SPAXX",
        "asset_type": "open_ended_fund",
        "quantity": Decimal("100"),
        "market_value": Decimal("100"),
        "currency": "USD",
        "sync_timestamp": _NOW,
        "received_at": _NOW,
        "sync_status": "succeeded",
        "data_freshness_status": "fresh",
        "cash_equivalent": True,
    }
    payload.update(overrides)
    return payload


def test_explicit_snaptrade_cash_equivalent_normalizes_to_internal_carrier() -> None:
    snapshot = SnapTradePositionResponse.model_validate(_position_payload()).to_provider_snapshot()

    assert snapshot.included_in_cash_balance is True


def test_explicit_false_and_historical_missing_cash_equivalent_remain_distinct() -> None:
    false_snapshot = SnapTradePositionResponse.model_validate(
        _position_payload(cash_equivalent=False)
    ).to_provider_snapshot()
    historical_snapshot = SnapTradePositionResponse.model_validate(
        _position_payload(cash_equivalent=None)
    ).to_provider_snapshot()

    assert false_snapshot.included_in_cash_balance is False
    assert historical_snapshot.included_in_cash_balance is None


def test_snaptrade_sdk_position_mapper_preserves_explicit_cash_equivalent() -> None:
    client = SnapTradeSDKClient.__new__(SnapTradeSDKClient)
    mapped = client._map_position(
        {
            "cash_equivalent": True,
            "units": "100",
            "price": "1",
            "currency": {"code": "USD"},
            "symbol": {
                "symbol": {
                    "symbol": "SPAXX",
                    "description": "Synthetic money-market fund",
                    "type": {"description": "Open Ended Fund"},
                }
            },
        },
        "synthetic-account",
        _NOW,
    )

    assert mapped["cash_equivalent"] is True


def test_non_boolean_cash_equivalent_fails_closed_to_nullable_carrier() -> None:
    snapshot = SnapTradePositionResponse.model_validate(
        _position_payload(cash_equivalent="true")
    ).to_provider_snapshot()

    assert snapshot.included_in_cash_balance is None


def test_public_stock_position_read_does_not_expose_cash_equivalent_carrier() -> None:
    payload = {
        "id": "00000000-0000-0000-0000-000000000001",
        "account_id": "00000000-0000-0000-0000-000000000002",
        "symbol": "SPAXX",
        "asset_type": "open_ended_fund",
        "quantity": Decimal("100"),
        "cost_basis": None,
        "market_price": None,
        "market_value": Decimal("100"),
        "source": "snaptrade",
        "source_ref": None,
        "data_freshness_status": "fresh",
        "raw_provider_payload": None,
        "as_of": _NOW,
        "created_at": _NOW,
        "updated_at": _NOW,
        "included_in_cash_balance": True,
    }

    read = StockPositionRead.model_validate(SimpleNamespace(**payload), from_attributes=True)

    assert "included_in_cash_balance" not in read.model_dump()
