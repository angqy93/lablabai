"""POST /api/scan and stream the SSE response, printing each event.

Usage:
    uv run python -m scripts.kickoff_scan NVIDIA NVDA low
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime

import httpx

# Windows console default cp1252 can't print common Unicode arrows.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


async def main(company: str, ticker: str | None, intensity: str) -> None:
    body = {
        "company_name": company,
        "company_ticker": ticker,
        "intensity": intensity,
        "additional_companies": [],
        "custom_keywords": [],
    }
    started = datetime.utcnow()
    print(f"[{started.isoformat()}] kicking off /api/scan for {company} (intensity={intensity})")

    async with httpx.AsyncClient(timeout=None) as client:
        async with client.stream(
            "POST",
            "http://127.0.0.1:8000/api/scan",
            json=body,
        ) as resp:
            print(f"  status {resp.status_code}")
            event = None
            async for line in resp.aiter_lines():
                if not line:
                    continue
                if line.startswith("event:"):
                    event = line[len("event:"):].strip()
                elif line.startswith("data:"):
                    raw = line[len("data:"):].strip()
                    try:
                        data = json.loads(raw)
                    except Exception:
                        data = {"_raw": raw[:200]}
                    summary = ""
                    if event == "phase":
                        summary = data.get("message", "")
                    elif event == "scrape_done":
                        summary = f"{data.get('company_name')} -> {data.get('result_count')} results (cache={data.get('from_cache')})"
                    elif event == "company_result":
                        lens_count = len(data.get("lenses", []))
                        sig_count = sum(len(l.get("signals", [])) for l in data.get("lenses", []))
                        summary = f"{data.get('company_name')} -> {sig_count} signals across {lens_count} lenses"
                    elif event == "ecosystem":
                        summary = f"{data.get('total_companies')} companies"
                    elif event == "reinforcement":
                        summary = f"{data.get('corroborations')} corroborations, {data.get('contradictions')} contradictions"
                    elif event == "summary":
                        summary = data.get("headline", "")[:200]
                    elif event == "verification":
                        summary = f"verified={data.get('verified')} score={data.get('score')}"
                    elif event == "complete":
                        summary = f"status={data.get('status')} signals={data.get('total_signals')}"
                    elif event == "error":
                        summary = f"{data.get('phase')}: {data.get('message')}"
                    elapsed = (datetime.utcnow() - started).total_seconds()
                    print(f"  [{elapsed:>5.1f}s] {event:<18} {summary}")
                    if event == "complete":
                        return


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "NVIDIA"
    ticker = sys.argv[2] if len(sys.argv) > 2 else None
    intensity = sys.argv[3] if len(sys.argv) > 3 else "low"
    asyncio.run(main(name, ticker, intensity))
