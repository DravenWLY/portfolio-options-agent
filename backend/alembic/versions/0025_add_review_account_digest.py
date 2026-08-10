"""add private selected-account digest to pre-trade checks

Revision ID: 0025_review_account_digest
Revises: 0024_position_cash_equiv
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0025_review_account_digest"
down_revision: str | None = "0024_position_cash_equiv"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pre_trade_check_runs",
        sa.Column("review_account_digest", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_pre_trade_check_review_account_digest",
        "pre_trade_check_runs",
        ["user_id", "review_account_digest"],
    )


def downgrade() -> None:
    op.drop_index("ix_pre_trade_check_review_account_digest", table_name="pre_trade_check_runs")
    op.drop_column("pre_trade_check_runs", "review_account_digest")
