from datetime import UTC, datetime

import pytest

from app.schemas.reports import SavedCurrentQuoteRead
from app.services.agent_team.tools import ToolRequest, execute_tool_request
from tests.services.agent_team.test_tools import _evidence_package


pytestmark = [pytest.mark.unit]


def _saved_quote() -> SavedCurrentQuoteRead:
    return SavedCurrentQuoteRead(
        symbol="XYZ",
        price="392.00",
        currency="USD",
        price_basis="as_traded",
        observed_at=datetime(2026, 8, 3, 15, tzinfo=UTC),
        collected_at=datetime(2026, 8, 3, 15, 5, tzinfo=UTC),
        source_label="Synthetic quote source",
        data_mode="synthetic",
        provider_status="available",
        freshness_status="fresh",
        session_state="open_session",
        session_complete=False,
        retention_classification="frozen_review_evidence",
        display_rights_classification="not_reviewed",
    )


def test_market_quote_tool_carries_frozen_quote_value_and_closed_metadata() -> None:
    evidence = _evidence_package().model_copy(update={"current_quote": _saved_quote()})

    result = execute_tool_request(
        ToolRequest(tool_name="market_quote_freshness", requesting_role="technical_analyst"),
        evidence=evidence,
    )

    quote_payload = result.summary_payload["current_quote"]
    assert quote_payload == {
        "price": "392.00",
        "currency": "USD",
        "price_basis": "as_traded",
        "observed_at": "2026-08-03T15:00:00+00:00",
        "collected_at": "2026-08-03T15:05:00+00:00",
        "session_state": "open_session",
        "session_complete": False,
        "freshness_status": "fresh",
    }
    assert "display_rights_classification" not in quote_payload


def test_historical_evidence_without_quote_does_not_invent_one_in_tool_payload() -> None:
    result = execute_tool_request(
        ToolRequest(tool_name="market_quote_freshness", requesting_role="technical_analyst"),
        evidence=_evidence_package(),
    )

    assert "current_quote" not in result.summary_payload
