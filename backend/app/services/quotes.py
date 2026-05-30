"""Yahoo Finance quote fetcher via yfinance.

Batched: one HTTP round-trip for many tickers. Cached in-memory for
5 minutes per ticker so dashboard navigation feels instant.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 300


def _normalise_ticker(t: str) -> str:
    """Yahoo Finance ticker normalisation. Most US tickers pass-through."""
    return t.strip().upper()


def _safe_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        f = float(v)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


def _build_quote_from_history(ticker: str, hist) -> dict[str, Any] | None:
    """Compute current price + day/week/month changes from a pandas DataFrame."""
    if hist is None or hist.empty:
        return None
    closes = hist["Close"].dropna()
    if closes.empty:
        return None

    last = _safe_float(closes.iloc[-1])
    prev = _safe_float(closes.iloc[-2]) if len(closes) > 1 else None
    week = _safe_float(closes.iloc[-5]) if len(closes) > 5 else None
    month = _safe_float(closes.iloc[-21]) if len(closes) > 21 else None

    def _pct(a: float | None, b: float | None) -> float | None:
        if a is None or b is None or b == 0:
            return None
        return round((a - b) / b * 100, 2)

    ohlc_30d = []
    for ts, row in hist.tail(30).iterrows():
        ohlc_30d.append(
            {
                "date": ts.date().isoformat(),
                "close": _safe_float(row.get("Close")),
                "open": _safe_float(row.get("Open")),
                "high": _safe_float(row.get("High")),
                "low": _safe_float(row.get("Low")),
                "volume": _safe_float(row.get("Volume")),
            }
        )

    return {
        "ticker": ticker,
        "current": last,
        "day_change_pct": _pct(last, prev),
        "week_change_pct": _pct(last, week),
        "month_change_pct": _pct(last, month),
        "ohlc_30d": ohlc_30d,
        "fetched_at": time.time(),
    }


def _fetch_batch_sync(tickers: list[str]) -> dict[str, dict[str, Any]]:
    """Blocking yfinance call. Runs in a thread executor."""
    if not tickers:
        return {}
    try:
        data = yf.download(
            tickers=tickers,
            period="90d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception as exc:  # network blip etc.
        logger.warning("yfinance batch download failed: %s", exc)
        return {}

    out: dict[str, dict[str, Any]] = {}
    if data is None or data.empty:
        return out

    if len(tickers) == 1:
        # yfinance ≥0.2.31 returns MultiIndex even for a single ticker.
        if isinstance(data.columns, pd.MultiIndex):
            data = data.droplevel("Ticker", axis=1)
        q = _build_quote_from_history(tickers[0], data)
        if q is not None:
            out[tickers[0]] = q
    else:
        for t in tickers:
            try:
                sub = data[t].dropna(how="all")
            except KeyError:
                continue
            q = _build_quote_from_history(t, sub)
            if q is not None:
                out[t] = q
    return out


async def fetch_quotes(tickers: list[str]) -> dict[str, dict[str, Any]]:
    """Return {ticker: {current, day_change_pct, week_change_pct,
    month_change_pct, ohlc_30d}}. Uses in-process cache."""
    norm = list({_normalise_ticker(t) for t in tickers if t})
    if not norm:
        return {}

    now = time.time()
    out: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for t in norm:
        cached = _CACHE.get(t)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            out[t] = cached[1]
        else:
            missing.append(t)

    if missing:
        loop = asyncio.get_running_loop()
        fresh = await loop.run_in_executor(None, _fetch_batch_sync, missing)
        for t, q in fresh.items():
            _CACHE[t] = (now, q)
            out[t] = q

    return out
