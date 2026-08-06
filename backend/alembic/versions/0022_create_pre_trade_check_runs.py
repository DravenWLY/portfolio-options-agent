"""create unified pre-trade-check admission ledger

Revision ID: 0022_create_pre_trade_check_runs
Revises: 0021_broker_account_nickname
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0022_create_pre_trade_check_runs"
down_revision: str | None = "0021_broker_acct_nickname"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pre_trade_check_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("report_thread_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_reference", sa.String(length=80), nullable=False),
        sa.Column("thread_reference", sa.String(length=80), nullable=False),
        sa.Column("report_reference", sa.String(length=80), nullable=False),
        sa.Column("idempotency_digest", sa.String(length=64), nullable=False),
        sa.Column("active_command_digest", sa.String(length=64), nullable=False),
        sa.Column("review_basis_digest", sa.String(length=64), nullable=False),
        sa.Column("review_basis_version_bundle_json", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("state", sa.String(length=40), server_default="preparing_review", nullable=False),
        sa.Column("reader_phase", sa.String(length=40), server_default="preparing_review", nullable=False),
        sa.Column("save_state", sa.String(length=20), server_default="not_saved", nullable=False),
        sa.Column("terminal_outcome", sa.String(length=60), nullable=True),
        sa.Column("suppression_marker", sa.String(length=40), nullable=True),
        sa.Column("suppression_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recovery_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("provider_attempt_started", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_thread_id"], ["report_threads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_digest", name="uq_pre_trade_check_user_idempotency"),
    )
    op.create_index("uq_pre_trade_check_run_reference", "pre_trade_check_runs", ["run_reference"], unique=True)
    op.create_index("uq_pre_trade_check_thread_reference", "pre_trade_check_runs", ["thread_reference"], unique=True)
    op.create_index("uq_pre_trade_check_report_reference", "pre_trade_check_runs", ["report_reference"], unique=True)
    op.create_index(
        "uq_pre_trade_check_user_active_command",
        "pre_trade_check_runs",
        ["user_id", "active_command_digest"],
        unique=True,
        postgresql_where=sa.text("terminal_outcome IS NULL"),
    )
    op.create_index("ix_pre_trade_check_review_basis", "pre_trade_check_runs", ["user_id", "review_basis_digest"])
    op.create_index("ix_pre_trade_check_lease", "pre_trade_check_runs", ["state", "lease_expires_at"])
    op.create_table(
        "pre_trade_check_work_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("command_digest", sa.String(length=64), nullable=False),
        sa.Column("command_payload_json", postgresql.JSONB(), nullable=False),
        sa.Column("lifecycle_state", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["pre_trade_check_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_pre_trade_check_work_item_run"),
    )
    op.create_index("ix_pre_trade_check_work_item_command", "pre_trade_check_work_items", ["command_digest"])


def downgrade() -> None:
    op.drop_index("ix_pre_trade_check_work_item_command", table_name="pre_trade_check_work_items")
    op.drop_table("pre_trade_check_work_items")
    op.drop_index("ix_pre_trade_check_lease", table_name="pre_trade_check_runs")
    op.drop_index("ix_pre_trade_check_review_basis", table_name="pre_trade_check_runs")
    op.drop_index("uq_pre_trade_check_user_active_command", table_name="pre_trade_check_runs")
    op.drop_index("uq_pre_trade_check_run_reference", table_name="pre_trade_check_runs")
    op.drop_index("uq_pre_trade_check_report_reference", table_name="pre_trade_check_runs")
    op.drop_index("uq_pre_trade_check_thread_reference", table_name="pre_trade_check_runs")
    op.drop_table("pre_trade_check_runs")
