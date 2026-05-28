"""ecosystem_edges.reason (G6)

Revision ID: e7c5f2b81a44
Revises: d4b8e2a91f73
Create Date: 2026-05-28 18:45:00.000000

G6 adds a per-edge reason column so the PeerImpactMap can render a
"why this peer is in this bucket" subtitle. NULL for legacy edges —
backfill via G7 force-rediscover.

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7c5f2b81a44"
down_revision: Union[str, Sequence[str], None] = "d4b8e2a91f73"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ecosystem_edges", sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("ecosystem_edges", "reason")
