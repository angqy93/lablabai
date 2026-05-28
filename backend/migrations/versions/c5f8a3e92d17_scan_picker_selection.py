"""scans.picker_selection (J7)

Revision ID: c5f8a3e92d17
Revises: b2e4f7a91c45
Create Date: 2026-05-28 16:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "c5f8a3e92d17"
down_revision: Union[str, Sequence[str], None] = "f3a1c4d2e9b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("picker_selection", JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scans", "picker_selection")
