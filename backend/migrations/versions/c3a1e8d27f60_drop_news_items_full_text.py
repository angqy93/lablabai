"""drop news_items.full_text columns (G2 supersedes F10)

Revision ID: c3a1e8d27f60
Revises: b2e4f7a91c45
Create Date: 2026-05-28 18:00:00.000000

G1 makes the F10 deep-fetch service redundant — every SERP query now
drives per-article browser_fetch directly. The full_text* columns
were never read by application code, so drop them.

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3a1e8d27f60"
down_revision: Union[str, Sequence[str], None] = "b2e4f7a91c45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("news_items", "full_text_source")
    op.drop_column("news_items", "full_text_fetched_at")
    op.drop_column("news_items", "full_text")


def downgrade() -> None:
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
