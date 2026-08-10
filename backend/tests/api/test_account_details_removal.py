from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.models.account import Account
from app.models.broker_account import BrokerAccount
from app.models.broker_connection import BrokerConnection
from app.models.broker_sync_run import BrokerSyncRun
from app.models.pre_trade_check import PreTradeCheckRun
from app.models.user import User
from app.schemas.pre_trade_checks import PreTradeCheckCommand
from app.schemas.reports import SavedReviewArtifactCreateRequest
from app.services.broker_import.providers.models import ProviderAccountSnapshot, ProviderConnectionSnapshot
from app.services.broker_import.refresh_connections import refresh_snaptrade_connections
from app.services.broker_import.removal import (
    AccountRemovalConflict,
    AccountRemovalNotFound,
    remove_account_from_portfolio_copilot,
)
from app.services.pre_trade_checks.admission import admit_pre_trade_check
from app.services.reports import crud as report_service
from app.services.trade_review.frontend_read import _opaque_account_reference


pytestmark = [pytest.mark.api, pytest.mark.db]

NOW = datetime(2026, 8, 10, 20, 0, tzinfo=UTC)


def _seed_account(
    db_session: Session,
    *,
    email_suffix: str = "owner",
    user: User | None = None,
    manual_account: bool = False,
) -> tuple[User, BrokerConnection, Account, BrokerAccount]:
    owner = user or User(display_name=f"Removal {email_suffix}", email=f"removal-{email_suffix}@example.com")
    if user is None:
        db_session.add(owner)
        db_session.flush()
    connection = BrokerConnection(
        user_id=owner.id,
        provider="snaptrade",
        broker_name="Fidelity",
        provider_connection_id=f"connection-{email_suffix}-{uuid4()}",
        connection_status="connected",
        sync_status="idle",
        data_freshness_status="fresh",
    )
    account = Account(
        user_id=owner.id,
        broker_name="Fidelity",
        account_type="taxable_individual",
        display_name="Removal account",
        base_currency="USD",
        is_manual=manual_account,
    )
    db_session.add_all((connection, account))
    db_session.flush()
    broker_account = BrokerAccount(
        broker_connection_id=connection.id,
        account_id=account.id,
        provider_account_id=f"provider-account-{email_suffix}-{uuid4()}",
        display_name="Removal account",
        user_nickname="Safe nickname",
        account_type="taxable_individual",
        base_currency="USD",
        sync_status="succeeded",
        data_freshness_status="fresh",
        last_successful_sync_at=NOW,
        raw_payload={"provider_secret": "must be scrubbed"},
    )
    db_session.add(broker_account)
    db_session.commit()
    db_session.refresh(broker_account)
    return owner, connection, account, broker_account


def _selected_account_command(account_reference: str) -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "stock_buy",
            "symbol": "XYZ",
            "quantity": "2",
            "price_assumption": "10",
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {"mode": "selected_account", "account_reference": account_reference},
        }
    )


def test_account_removal_soft_deletes_and_scrubs_only_the_owned_account(db_session: Session) -> None:
    user, connection, account, broker_account = _seed_account(db_session)
    reference = _opaque_account_reference(broker_account.id)

    remove_account_from_portfolio_copilot(db_session, user.id, reference, now=NOW)

    tombstone = db_session.get(BrokerAccount, broker_account.id)
    stored_account = db_session.get(Account, account.id)
    stored_connection = db_session.get(BrokerConnection, connection.id)
    assert tombstone is not None
    assert tombstone.deleted_at == NOW
    assert tombstone.broker_connection_id == connection.id
    assert tombstone.provider_account_id == broker_account.provider_account_id
    assert tombstone.account_id is None
    assert tombstone.raw_payload is None
    assert tombstone.user_nickname is None
    assert tombstone.display_name == "Removed account"
    assert tombstone.last_successful_sync_at is None
    assert stored_account is not None and stored_account.deleted_at == NOW
    assert stored_connection is not None and stored_connection.deleted_at is None


def test_account_removal_endpoint_returns_only_static_success_object(
    client: TestClient,
    db_session: Session,
) -> None:
    user, _connection, _account, broker_account = _seed_account(db_session, email_suffix="endpoint")
    reference = _opaque_account_reference(broker_account.id)

    response = client.delete(f"/users/{user.id}/account-details/{reference}")

    assert response.status_code == 200
    assert response.json() == {
        "status": "removed",
        "message": "Account removed from Portfolio Copilot.",
    }
    rendered = response.text
    assert reference not in rendered
    assert str(broker_account.id) not in rendered


def test_account_removal_active_work_conflict_is_static_and_non_mutating(db_session: Session) -> None:
    user, connection, account, broker_account = _seed_account(db_session)
    reference = _opaque_account_reference(broker_account.id)
    db_session.add(
        BrokerSyncRun(
            broker_connection_id=connection.id,
            broker_account_id=broker_account.id,
            trigger="manual",
            status="queued",
        )
    )
    db_session.commit()

    with pytest.raises(AccountRemovalConflict):
        remove_account_from_portfolio_copilot(db_session, user.id, reference)

    db_session.expire_all()
    stored = db_session.get(BrokerAccount, broker_account.id)
    assert stored is not None and stored.deleted_at is None and stored.raw_payload is not None


def test_account_removal_blocks_active_selected_account_review_by_private_digest(db_session: Session) -> None:
    user, _connection, _account, broker_account = _seed_account(db_session)
    reference = _opaque_account_reference(broker_account.id)
    admission = admit_pre_trade_check(
        db_session,
        user.id,
        _selected_account_command(reference),
        "removal-review-key-123456",
        digest_key=b"test-only-key",
    )
    stored_run = db_session.get(PreTradeCheckRun, admission.record.id)
    assert stored_run is not None
    assert stored_run.review_account_digest is not None

    with pytest.raises(AccountRemovalConflict):
        remove_account_from_portfolio_copilot(
            db_session,
            user.id,
            reference,
            digest_key=b"test-only-key",
        )


def test_account_removal_blocks_nonterminal_historical_null_review_digest_but_terminal_does_not(
    db_session: Session,
) -> None:
    user, _connection, _account, broker_account = _seed_account(db_session, email_suffix="historical-review")
    reference = _opaque_account_reference(broker_account.id)
    admission = admit_pre_trade_check(
        db_session,
        user.id,
        _selected_account_command(reference),
        "historical-review-key-123456",
        digest_key=b"test-only-key",
    )
    stored_run = db_session.get(PreTradeCheckRun, admission.record.id)
    assert stored_run is not None
    stored_run.review_account_digest = None
    db_session.commit()

    with pytest.raises(AccountRemovalConflict):
        remove_account_from_portfolio_copilot(db_session, user.id, reference, digest_key=b"test-only-key")

    stored_run.terminal_outcome = "completed"
    db_session.commit()
    remove_account_from_portfolio_copilot(db_session, user.id, reference, now=NOW)


def test_account_removal_preserves_shared_nonmanual_account_for_active_sibling(db_session: Session) -> None:
    user, connection, account, broker_account = _seed_account(db_session, email_suffix="sibling")
    sibling = BrokerAccount(
        broker_connection_id=connection.id,
        account_id=account.id,
        provider_account_id=f"sibling-provider-account-{uuid4()}",
        display_name="Sibling account",
        account_type="taxable_individual",
        base_currency="USD",
        sync_status="succeeded",
        data_freshness_status="fresh",
        last_successful_sync_at=NOW,
    )
    db_session.add(sibling)
    db_session.commit()

    remove_account_from_portfolio_copilot(db_session, user.id, _opaque_account_reference(broker_account.id), now=NOW)

    db_session.expire_all()
    stored_account = db_session.get(Account, account.id)
    stored_sibling = db_session.get(BrokerAccount, sibling.id)
    assert stored_account is not None and stored_account.deleted_at is None
    assert stored_sibling is not None and stored_sibling.deleted_at is None


def test_account_removal_never_deletes_linked_manual_account(db_session: Session) -> None:
    user, _connection, account, broker_account = _seed_account(
        db_session,
        email_suffix="manual-linked",
        manual_account=True,
    )

    remove_account_from_portfolio_copilot(db_session, user.id, _opaque_account_reference(broker_account.id), now=NOW)

    db_session.expire_all()
    stored_account = db_session.get(Account, account.id)
    assert stored_account is not None and stored_account.deleted_at is None


def test_account_removal_not_found_boundary_is_shared(db_session: Session) -> None:
    user, _connection, _account, broker_account = _seed_account(db_session)
    other_user = User(display_name="Other", email="removal-other@example.com")
    db_session.add(other_user)
    db_session.commit()
    reference = _opaque_account_reference(broker_account.id)

    for owner_id, candidate in (
        (user.id, "not-an-account-reference"),
        (user.id, "acctref_0123456789abcdef0123"),
        (other_user.id, reference),
    ):
        with pytest.raises(AccountRemovalNotFound):
            remove_account_from_portfolio_copilot(db_session, owner_id, candidate)

    remove_account_from_portfolio_copilot(db_session, user.id, reference, now=NOW)
    with pytest.raises(AccountRemovalNotFound):
        remove_account_from_portfolio_copilot(db_session, user.id, reference)


def test_account_removal_endpoint_error_matrix_is_static_and_no_echo(
    client: TestClient,
    db_session: Session,
) -> None:
    user, connection, _account, broker_account = _seed_account(db_session, email_suffix="route-matrix")
    reference = _opaque_account_reference(broker_account.id)
    other_user = User(display_name="Route matrix other", email="route-matrix-other@example.com")
    db_session.add(other_user)
    db_session.add(
        BrokerSyncRun(
            broker_connection_id=connection.id,
            broker_account_id=broker_account.id,
            trigger="manual",
            status="running",
        )
    )
    db_session.commit()

    candidates = [
        (user.id, "not-an-account-reference", 404),
        (other_user.id, reference, 404),
        (user.id, f"acctref_{'0' * 32}", 404),
        (user.id, reference, 409),
    ]
    sensitive = {
        reference,
        str(broker_account.id),
        broker_account.provider_account_id,
        connection.provider_connection_id,
        "provider_secret",
        "balance",
        "position",
    }
    for owner_id, candidate, expected_status in candidates:
        response = client.delete(f"/users/{owner_id}/account-details/{candidate}")
        assert response.status_code == expected_status
        rendered = response.text.lower()
        assert all(token.lower() not in rendered for token in sensitive)


def test_account_removal_preserves_frozen_report_list_and_detail_readback(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, _connection, _account, broker_account = _seed_account(db_session, email_suffix="frozen-report")
    source_reference = "workspace_removalfreeze1"
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference=source_reference,
        title="Frozen removal review",
        report_type="trade_review",
        scope_metadata={
            "review_account": {
                "account_reference": "acctref_removalfreeze1",
                "display_label": "Selected account",
                "account_kind_label": "Taxable brokerage",
                "is_review_account": True,
                "is_included_in_portfolio_scope": True,
                "is_account_level_feasibility_source": True,
            },
            "portfolio_context_scope": {
                "scope_reference": "scope_removalfreeze1",
                "scope_mode": "selected_context",
                "display_label": "Selected context",
                "selection_mode": "latest_available",
                "context_reference": "ctx_removalfreeze1",
                "included_account_labels": (),
                "excluded_account_labels": (),
                "account_level_feasibility_evaluated": True,
                "account_level_feasibility_label": "Account-level feasibility evaluated",
                "caveat_codes": (),
            },
            "scope_summary_label": "Review account selected · Context scope: Selected context.",
            "account_level_feasibility_evaluated": True,
            "scope_caveat_codes": (),
        },
        deterministic_summary={
            "supported_flow": "stock_buy",
            "review_flow_label": "Stock buy",
            "symbol_or_underlying": "XYZ",
            "review_actionability_status": "analysis_only",
            "actionability_label": "Analysis-only review",
            "highest_severity": "warning",
            "report_status": "generated",
            "broker_snapshot_freshness_label": "Synthetic snapshot",
            "market_quote_freshness_label": "Synthetic quote",
            "caveat_codes": (),
        },
    )
    assert report_service.record_saved_review_source(db_session, user.id, source_payload) is not None
    saved = client.post(
        f"/users/{user.id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": source_reference,
            "title": "Frozen removal review",
            "report_type": "trade_review",
        },
    )
    assert saved.status_code == 201
    thread_id = client.get(f"/users/{user.id}/reports").json()[0]["id"]
    before_list = client.get(f"/users/{user.id}/reports")
    before_detail = client.get(f"/users/{user.id}/reports/{thread_id}")
    assert before_list.status_code == before_detail.status_code == 200
    frozen_list = before_list.content
    frozen_detail = before_detail.content

    def _unexpected_work(*_: object, **__: object) -> object:
        raise AssertionError(
            "frozen report removal readback must not rerun provider, source, calculation, or generation work"
        )

    from app.api.routes import reports as report_routes
    from app.services.agent_team import tool_mediated_report
    from app.services.reports import agent_team_report as agent_team_report_service

    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _unexpected_work)
    monkeypatch.setattr(tool_mediated_report, "execute_tool_request", _unexpected_work)
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", _unexpected_work)
    monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", _unexpected_work)
    monkeypatch.setattr(report_routes, "_resolve_edgar_report_evidence_generation_context", _unexpected_work)

    remove_response = client.delete(
        f"/users/{user.id}/account-details/{_opaque_account_reference(broker_account.id)}"
    )
    assert remove_response.status_code == 200
    after_list = client.get(f"/users/{user.id}/reports")
    after_detail = client.get(f"/users/{user.id}/reports/{thread_id}")
    assert after_list.content == frozen_list
    assert after_detail.content == frozen_detail


class _RefreshAdapter:
    def __init__(self, account_snapshots: list[ProviderAccountSnapshot]) -> None:
        self.account_snapshots = account_snapshots
        self.calls: list[str] = []

    def list_connections(self, user_ref: str) -> list[ProviderConnectionSnapshot]:
        self.calls.append("list_connections")
        return [
            ProviderConnectionSnapshot(
                provider="snaptrade",
                broker_name="Fidelity",
                provider_connection_id="refresh-connection",
                connection_status="connected",
                sync_status="succeeded",
                data_freshness_status="fresh",
                sync_timestamp=NOW,
                received_at=NOW,
            )
        ]

    def list_accounts(self, connection_ref: str) -> list[ProviderAccountSnapshot]:
        self.calls.append("list_accounts")
        return self.account_snapshots

    def get_balances(self, provider_account_id: str) -> object:
        raise AssertionError("tombstone refresh must not acquire account balances")

    def get_positions(self, provider_account_id: str) -> object:
        raise AssertionError("tombstone refresh must not acquire account positions")

    def get_option_positions(self, provider_account_id: str) -> object:
        raise AssertionError("tombstone refresh must not acquire account option positions")


def test_refresh_suppresses_tombstone_and_continues_with_unrelated_account(db_session: Session) -> None:
    user, connection, account, broker_account = _seed_account(db_session, email_suffix="refresh")
    connection.provider_connection_id = "refresh-connection"
    db_session.commit()
    remove_account_from_portfolio_copilot(
        db_session,
        user.id,
        _opaque_account_reference(broker_account.id),
        now=NOW,
    )

    other_snapshot = ProviderAccountSnapshot(
        provider="snaptrade",
        provider_connection_id="refresh-connection",
        provider_account_id="other-provider-account",
        display_name="Other account",
        account_type="taxable_individual",
        base_currency="USD",
        sync_status="succeeded",
        data_freshness_status="fresh",
        sync_timestamp=NOW,
        received_at=NOW,
    )
    adapter = _RefreshAdapter(
        [
            ProviderAccountSnapshot(
                provider="snaptrade",
                provider_connection_id="refresh-connection",
                provider_account_id=broker_account.provider_account_id,
                display_name="Removed account should stay suppressed",
                account_type="taxable_individual",
                base_currency="USD",
                sync_status="succeeded",
                data_freshness_status="fresh",
                sync_timestamp=NOW,
                received_at=NOW,
            ),
            other_snapshot,
        ]
    )

    sync_run = refresh_snaptrade_connections(db_session, user.id, adapter)

    assert sync_run.accounts_count == 1
    assert db_session.scalar(
        select(BrokerAccount.id).where(BrokerAccount.provider_account_id == broker_account.provider_account_id)
    ) == broker_account.id
    assert db_session.scalar(
        select(BrokerAccount.id).where(BrokerAccount.provider_account_id == "other-provider-account")
    ) is not None
    assert db_session.scalar(select(Account.id).where(Account.id == account.id, Account.deleted_at.is_(None))) is None
    assert adapter.calls == ["list_connections", "list_accounts"]
