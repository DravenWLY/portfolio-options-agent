import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.broker_account import BrokerAccount
from app.models.broker_connection import BrokerConnection
from app.schemas.trade_review_workspace import validate_account_reference
from app.services.broker_import.references import opaque_account_reference


pytestmark = [pytest.mark.api, pytest.mark.db]


def _create_connection(client: TestClient, db_session: Session) -> BrokerConnection:
    user_response = client.post("/users", json={"display_name": "Broker Account Owner"})
    assert user_response.status_code == 201
    user_id = user_response.json()["id"]
    connection = BrokerConnection(
        user_id=user_id,
        provider="snaptrade",
        broker_name="Fidelity Demo",
        provider_connection_id="demo-connection",
        connection_status="connected",
        sync_status="succeeded",
        data_freshness_status="fresh",
    )
    db_session.add(connection)
    db_session.commit()
    db_session.refresh(connection)
    return connection


def test_list_broker_accounts_for_connection(
    client: TestClient,
    db_session: Session,
) -> None:
    connection = _create_connection(client, db_session)
    broker_account = BrokerAccount(
        broker_connection_id=connection.id,
        provider_account_id="demo-provider-account",
        display_name="Demo Taxable Account",
        account_type="taxable_individual",
        base_currency="USD",
        sync_status="succeeded",
        data_freshness_status="fresh",
        raw_payload={"synthetic": True, "private_provider_detail": "not returned"},
    )
    db_session.add(broker_account)
    db_session.commit()

    response = client.get(f"/users/{connection.user_id}/broker-connections/{connection.id}/accounts")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert "provider_account_id" not in payload[0]
    assert payload[0]["account_type"] == "taxable_individual"
    assert payload[0]["account_reference"] == opaque_account_reference(broker_account.id)
    validate_account_reference(payload[0]["account_reference"])
    assert "raw_payload" not in response.text
    assert "private_provider_detail" not in response.text


def test_broker_account_reference_is_stable_and_accepted_by_removal(
    client: TestClient,
    db_session: Session,
) -> None:
    connection = _create_connection(client, db_session)
    broker_account = BrokerAccount(
        broker_connection_id=connection.id,
        provider_account_id="provider-account-for-removal",
        display_name="Account for removal",
        account_type="taxable_individual",
        base_currency="USD",
        sync_status="succeeded",
        data_freshness_status="fresh",
        raw_payload={"private": "must remain private"},
    )
    db_session.add(broker_account)
    db_session.commit()
    db_session.refresh(broker_account)

    first = client.get(f"/users/{connection.user_id}/broker-connections/{connection.id}/accounts")
    second = client.get(f"/users/{connection.user_id}/broker-connections/{connection.id}/accounts")
    assert first.status_code == second.status_code == 200
    first_row = first.json()[0]
    second_row = second.json()[0]
    assert first_row["account_reference"] == second_row["account_reference"]
    assert first_row["account_reference"] == opaque_account_reference(broker_account.id)
    assert str(broker_account.id) not in first_row["account_reference"]
    assert broker_account.provider_account_id not in first_row["account_reference"]
    assert str(connection.id) not in first_row["account_reference"]
    assert "private" not in first_row["account_reference"]

    db_session.expire_all()
    unchanged = db_session.get(BrokerAccount, broker_account.id)
    assert unchanged is not None and unchanged.deleted_at is None and unchanged.raw_payload is not None

    removal = client.delete(
        f"/users/{connection.user_id}/account-details/{first_row['account_reference']}"
    )
    assert removal.status_code == 200


def test_broker_account_list_is_user_scoped_for_cross_user_connection(
    client: TestClient,
    db_session: Session,
) -> None:
    connection = _create_connection(client, db_session)
    other_user_response = client.post("/users", json={"display_name": "Other broker account user"})
    assert other_user_response.status_code == 201

    response = client.get(
        f"/users/{other_user_response.json()['id']}/broker-connections/{connection.id}/accounts"
    )

    assert response.status_code == 404
    assert "account_reference" not in response.text


def test_list_broker_accounts_for_connection_uses_stable_display_order(
    client: TestClient,
    db_session: Session,
) -> None:
    connection = _create_connection(client, db_session)
    db_session.add_all(
        [
            BrokerAccount(
                broker_connection_id=connection.id,
                provider_account_id="provider-individual",
                display_name="Individual",
                account_type="taxable_individual",
            ),
            BrokerAccount(
                broker_connection_id=connection.id,
                provider_account_id="provider-roth",
                display_name="ROTH IRA",
                account_type="roth_ira",
            ),
            BrokerAccount(
                broker_connection_id=connection.id,
                provider_account_id="provider-cash-management",
                display_name="Cash Management (Individual)",
                account_type="taxable_individual",
            ),
        ]
    )
    db_session.commit()

    response = client.get(f"/users/{connection.user_id}/broker-connections/{connection.id}/accounts")

    assert response.status_code == 200
    assert [item["display_name"] for item in response.json()] == [
        "Cash Management (Individual)",
        "Individual",
        "ROTH IRA",
    ]


def test_list_broker_accounts_for_missing_connection_returns_404(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.get(
        "/users/00000000-0000-0000-0000-000000000001/"
        "broker-connections/00000000-0000-0000-0000-000000000001/accounts"
    )

    assert response.status_code == 404
