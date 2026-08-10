"""add normalized position and cash classification carriers

Revision ID: 0023_position_cash_classify
Revises: 0022_create_pre_trade_check_runs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0023_position_cash_classify"
down_revision: str | None = "0022_create_pre_trade_check_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "cash_balances",
        sa.Column("cash_balance_relationship", sa.String(length=40), server_default="unknown", nullable=False),
    )
    op.add_column(
        "stock_positions",
        sa.Column("instrument_category", sa.String(length=40), server_default="unknown", nullable=False),
    )
    op.add_column(
        "stock_positions",
        sa.Column("account_cash_role", sa.String(length=40), server_default="unconfirmed", nullable=False),
    )
    op.add_column("stock_positions", sa.Column("account_cash_role_basis", sa.String(length=60), nullable=True))


def downgrade() -> None:
    op.drop_column("stock_positions", "account_cash_role_basis")
    op.drop_column("stock_positions", "account_cash_role")
    op.drop_column("stock_positions", "instrument_category")
    op.drop_column("cash_balances", "cash_balance_relationship")
