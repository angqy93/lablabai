"""company.discovery_attempted_at (F8)

Revision ID: a1c9f3e8b201
Revises: 4849add9d450
Create Date: 2026-05-28 13:30:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c9f3e8b201"
down_revision: Union[str, Sequence[str], None] = "4849add9d450"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column(
            "discovery_attempted_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("companies", "discovery_attempted_at")
