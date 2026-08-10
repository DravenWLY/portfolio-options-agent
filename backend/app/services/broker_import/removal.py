from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.broker_account import BrokerAccount
from app.models.broker_connection import BrokerConnection
from app.models.broker_sync_run import BrokerSyncRun
from app.models.pre_trade_check import PreTradeCheckRun
from app.schemas.trade_review_workspace import validate_account_reference
from app.services.pre_trade_checks.admission import review_account_digest


class AccountRemovalNotFound(Exception):
    """Ownership-safe not-found boundary for account removal."""


class AccountRemovalConflict(Exception):
    """Static active-work conflict for account removal."""


def remove_account_from_portfolio_copilot(
    db: Session,
    user_id: UUID,
    account_reference: str,
    *,
    digest_key: bytes | None = None,
    now: datetime | None = None,
) -> None:
    """Soft-delete one owned imported account and retain its suppression tombstone."""

    try:
        resolved_reference = validate_account_reference(account_reference)
    except ValueError:
        raise AccountRemovalNotFound from None

    broker_account = _locked_owned_broker_account(db, user_id, resolved_reference)
    if broker_account is None:
        raise AccountRemovalNotFound

    if _active_sync_exists(db, broker_account.id) or _active_review_exists(
        db,
        user_id,
        resolved_reference,
        digest_key=digest_key,
    ):
        raise AccountRemovalConflict

    removed_at = now or datetime.now(UTC)
    linked_account = _locked_account(db, broker_account.account_id)
    if linked_account is not None and not linked_account.is_manual:
        active_sibling_exists = db.scalar(
            select(BrokerAccount.id)
            .where(
                BrokerAccount.account_id == linked_account.id,
                BrokerAccount.id != broker_account.id,
                BrokerAccount.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if active_sibling_exists is None:
            linked_account.deleted_at = removed_at

    # Preserve only the provider connection/key pair needed to suppress a
    # future re-import. All reader, portfolio, sync, and raw-provider fields
    # are scrubbed from the tombstone.
    broker_account.account_id = None
    broker_account.display_name = "Removed account"
    broker_account.user_nickname = None
    broker_account.account_type = "other"
    broker_account.base_currency = "USD"
    broker_account.sync_status = "removed"
    broker_account.data_freshness_status = "unknown"
    broker_account.last_successful_sync_at = None
    broker_account.raw_payload = None
    broker_account.deleted_at = removed_at
    db.commit()


def _locked_owned_broker_account(
    db: Session,
    user_id: UUID,
    account_reference: str,
) -> BrokerAccount | None:
    accounts = db.scalars(
        select(BrokerAccount)
        .join(BrokerConnection, BrokerAccount.broker_connection_id == BrokerConnection.id)
        .where(
            BrokerAccount.deleted_at.is_(None),
            BrokerConnection.user_id == user_id,
            BrokerConnection.deleted_at.is_(None),
        )
        .with_for_update()
    ).all()
    for account in accounts:
        if _opaque_account_reference(account.id) == account_reference:
            return account
    return None


def _active_sync_exists(db: Session, broker_account_id: UUID) -> bool:
    return (
        db.scalar(
            select(BrokerSyncRun.id)
            .where(
                BrokerSyncRun.broker_account_id == broker_account_id,
                BrokerSyncRun.status.in_(("queued", "running")),
            )
            .with_for_update()
        )
        is not None
    )


def _active_review_exists(
    db: Session,
    user_id: UUID,
    account_reference: str,
    *,
    digest_key: bytes | None,
) -> bool:
    digest = review_account_digest(user_id, account_reference, digest_key=digest_key)
    return (
        db.scalar(
            select(PreTradeCheckRun.id)
            .where(
                PreTradeCheckRun.user_id == user_id,
                PreTradeCheckRun.terminal_outcome.is_(None),
                or_(
                    PreTradeCheckRun.review_account_digest == digest,
                    PreTradeCheckRun.review_account_digest.is_(None),
                ),
            )
            .with_for_update()
        )
        is not None
    )


def _locked_account(db: Session, account_id: UUID | None) -> Account | None:
    if account_id is None:
        return None
    return db.scalar(select(Account).where(Account.id == account_id).with_for_update())


def _opaque_account_reference(value: object) -> str:
    from app.services.trade_review.frontend_read import _opaque_account_reference as project_reference

    return project_reference(value)
