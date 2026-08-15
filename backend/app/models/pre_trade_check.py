from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PreTradeCheckRun(Base):
    """Private admission ledger for the unified pre-trade-check command.

    This table intentionally stores digests and closed state only. The submitted
    command is held separately in the strict private work-item table and never
    placed in a generic snapshot column.
    """

    __tablename__ = "pre_trade_check_runs"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_digest", name="uq_pre_trade_check_user_idempotency"),
        Index(
            "uq_pre_trade_check_user_active_command",
            "user_id",
            "active_command_digest",
            unique=True,
            postgresql_where=text("terminal_outcome IS NULL"),
        ),
        Index("uq_pre_trade_check_run_reference", "run_reference", unique=True),
        Index("uq_pre_trade_check_thread_reference", "thread_reference", unique=True),
        Index("uq_pre_trade_check_report_reference", "report_reference", unique=True),
        Index("ix_pre_trade_check_review_basis", "user_id", "review_basis_digest"),
        Index("ix_pre_trade_check_review_account_digest", "user_id", "review_account_digest"),
        Index("ix_pre_trade_check_suppression_command", "user_id", "suppression_command_digest"),
        Index("ix_pre_trade_check_lease", "state", "lease_expires_at"),
    )

    id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    report_thread_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("report_threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_run_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_reference: Mapped[str] = mapped_column(String(80), nullable=False)
    thread_reference: Mapped[str] = mapped_column(String(80), nullable=False)
    report_reference: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    active_command_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    review_basis_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    suppression_command_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_account_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_basis_version_bundle_json: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="preparing_review", server_default="preparing_review")
    reader_phase: Mapped[str] = mapped_column(String(40), nullable=False, default="preparing_review", server_default="preparing_review")
    save_state: Mapped[str] = mapped_column(String(20), nullable=False, default="not_saved", server_default="not_saved")
    terminal_outcome: Mapped[str | None] = mapped_column(String(60), nullable=True)
    suppression_marker: Mapped[str | None] = mapped_column(String(40), nullable=True)
    suppression_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    provider_attempt_started: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class PreTradeCheckWorkItem(Base):
    """Private strict command work item; never exposed through a read route."""

    __tablename__ = "pre_trade_check_work_items"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_pre_trade_check_work_item_run"),
        Index("ix_pre_trade_check_work_item_command", "command_digest"),
    )

    id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("pre_trade_check_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    command_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    command_payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(String(20), nullable=False, default="queued", server_default="queued")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
