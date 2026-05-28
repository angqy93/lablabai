"""news_items.full_text columns (F10)

Revision ID: b2e4f7a91c45
Revises: a1c9f3e8b201
Create Date: 2026-05-28 15:30:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2e4f7a91c45"
down_revision: Union[str, Sequence[str], None] = "a1c9f3e8b201"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("news_items", sa.Column("full_text", sa.Text(), nullable=True))
    op.add_column(
        "news_items",
        sa.Column(
            "full_text_fetched_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "news_items",
        sa.Column("full_text_source", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("news_items", "full_text_source")
    op.drop_column("news_items", "full_text_fetched_at")
    op.drop_column("news_items", "full_text")
