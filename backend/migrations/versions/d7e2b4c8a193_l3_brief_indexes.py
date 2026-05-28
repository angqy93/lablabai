"""L3: covering indexes for brief + news endpoints

Revision ID: d7e2b4c8a193
Revises: c5f8a3e92d17
Create Date: 2026-05-29 10:30:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op


revision: str = "d7e2b4c8a193"
down_revision: Union[str, Sequence[str], None] = "c5f8a3e92d17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_bottleneck_scan_severity",
        "bottlenecks",
        ["scan_id", "severity"],
        unique=False,
    )
    op.create_index(
        "ix_exposure_scan_severity",
        "company_exposures",
        ["scan_id", "severity"],
        unique=False,
    )
    op.create_index(
        "ix_news_company_score",
        "news_items",
        ["company_id", "importance_score"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_news_company_score", table_name="news_items")
    op.drop_index("ix_exposure_scan_severity", table_name="company_exposures")
    op.drop_index("ix_bottleneck_scan_severity", table_name="bottlenecks")
