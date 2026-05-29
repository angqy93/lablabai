"""schedule_configs: add clock-anchored daily cron columns

Revision ID: e2f4a8c1d9b7
Revises: d7e2b4c8a193
Create Date: 2026-05-29 14:00:00.000000

Adds scheduled_hour_utc + scheduled_minute_utc so the watchlist cron
can fire at a fixed wall-clock time each day instead of every N hours.
NULL on both columns preserves the legacy frequency_hours behaviour.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2f4a8c1d9b7"
down_revision: Union[str, Sequence[str], None] = "d7e2b4c8a193"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "schedule_configs",
        sa.Column("scheduled_hour_utc", sa.Integer(), nullable=True),
    )
    op.add_column(
        "schedule_configs",
        sa.Column("scheduled_minute_utc", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("schedule_configs", "scheduled_minute_utc")
    op.drop_column("schedule_configs", "scheduled_hour_utc")
