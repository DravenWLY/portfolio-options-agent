"""add private model-independent suppression command digest

Revision ID: 0026_suppression_command
Revises: 0025_review_account_digest
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0026_suppression_command"
down_revision: str | None = "0025_review_account_digest"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pre_trade_check_runs",
        sa.Column("suppression_command_digest", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_pre_trade_check_suppression_command",
        "pre_trade_check_runs",
        ["user_id", "suppression_command_digest"],
    )


def downgrade() -> None:
    op.drop_index("ix_pre_trade_check_suppression_command", table_name="pre_trade_check_runs")
    op.drop_column("pre_trade_check_runs", "suppression_command_digest")
