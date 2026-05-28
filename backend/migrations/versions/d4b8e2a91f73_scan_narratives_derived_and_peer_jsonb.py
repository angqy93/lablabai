"""scans.narratives + derived_plays + peer_exposures JSONB (G4 + G6)

Revision ID: d4b8e2a91f73
Revises: c3a1e8d27f60
Create Date: 2026-05-28 18:20:00.000000

G4 wires narrative_agent + propagation_agent into the scan pipeline and
denormalises their outputs onto the Scan row so /api/summary and
/api/recommendation read directly instead of firing lazy LLM calls.

G6's PeerImpactMap pulls per-peer exposure from scans.peer_exposures.

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "d4b8e2a91f73"
down_revision: Union[str, Sequence[str], None] = "c3a1e8d27f60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("scans", sa.Column("narratives", JSONB(), nullable=True))
    op.add_column("scans", sa.Column("derived_plays", JSONB(), nullable=True))
    op.add_column("scans", sa.Column("peer_exposures", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("scans", "peer_exposures")
    op.drop_column("scans", "derived_plays")
    op.drop_column("scans", "narratives")
