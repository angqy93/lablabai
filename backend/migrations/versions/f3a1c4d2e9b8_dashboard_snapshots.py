"""dashboard_snapshots + scan_calendar view + companies.cron_enabled (J1, J6)

Revision ID: f3a1c4d2e9b8
Revises: e7c5f2b81a44
Create Date: 2026-05-28 22:00:00.000000

v0.7 J1: dashboard_snapshots table holds one prebuilt JSONB payload per
(scan, company). scan_calendar view powers the date picker. J6 adds
companies.cron_enabled so the daily cron iterates an explicit opt-in list.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "f3a1c4d2e9b8"
down_revision: Union[str, Sequence[str], None] = "e7c5f2b81a44"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dashboard_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "scan_id",
            sa.Integer(),
            sa.ForeignKey("scans.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "company_id",
            sa.Integer(),
            sa.ForeignKey("companies.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("scan_date", sa.Date(), nullable=False, index=True),
        sa.Column(
            "payload",
            JSONB(),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "built_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("scan_id", "company_id", name="uq_dashboard_snap"),
    )
    op.create_index(
        "ix_dash_snap_company_date",
        "dashboard_snapshots",
        ["company_id", "scan_date"],
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW scan_calendar AS
        SELECT
            s.primary_id          AS company_id,
            c.name                AS company_name,
            date(s.completed_at)  AS scan_date,
            s.id                  AS scan_id,
            s.status              AS status,
            s.intensity           AS intensity
        FROM scans s
        JOIN companies c ON c.id = s.primary_id
        WHERE s.status = 'completed' AND s.completed_at IS NOT NULL
        ORDER BY s.primary_id, scan_date DESC;
        """
    )

    op.add_column(
        "companies",
        sa.Column(
            "cron_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("companies", "cron_enabled")
    op.execute("DROP VIEW IF EXISTS scan_calendar")
    op.drop_index("ix_dash_snap_company_date", table_name="dashboard_snapshots")
    op.drop_table("dashboard_snapshots")
