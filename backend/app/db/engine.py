"""Async SQLAlchemy engine + session factory for Neon Postgres."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(
    settings.database_url_async,
    pool_pre_ping=True,
    # Pool sized for /api/scan: 19-company scans hit get_cached() in parallel.
    # Too big -> Neon free tier resets new TLS handshakes (ConnectionResetError);
    # too small -> QueuePool timeouts. 12+8 balances both for low intensity.
    pool_size=12,
    max_overflow=8,
    pool_timeout=60,
    pool_recycle=300,
    echo=False,
)

SessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
