"""add nullable position cash-equivalent carrier

Revision ID: 0024_position_cash_equiv
Revises: 0023_position_cash_classify
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0024_position_cash_equiv"
down_revision: str | None = "0023_position_cash_classify"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "stock_positions",
        sa.Column("included_in_cash_balance", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("stock_positions", "included_in_cash_balance")
