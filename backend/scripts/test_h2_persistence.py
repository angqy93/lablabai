"""End-to-end validation for v0.6 H2 + H3.

Runs a scan with NVIDIA + 4 additional companies via POST /api/scan,
watches the SSE stream until complete, then queries the DB to prove
rows actually got persisted.

Prints a timing report at the end.
"""

from __future__ import annotations

import asyncio
import json
import time

import httpx
from sqlalchemy import select, func

from app.db.engine import SessionLocal
from app.db.models import (
    Bottleneck,
    CompanyExposure,
    CompanyScan,
    DerivedExposure,
    NewsItem,
    Scan,
)


# NVIDIA primary + 4 hand-picked peers (one per ecosystem category).
# H9: each entry carries relation_type so the backend H6 can build
# the ecosystem without calling ecosystem_agent.
ADDITIONAL_COMPANIES = [
    {"name": "Advanced Micro Devices", "ticker": "AMD", "relation_type": "competitor"},
    {"name": "Microsoft Corporation", "ticker": "MSFT", "relation_type": "customer"},
    {"name": "Taiwan Semiconductor Manufacturing Company", "ticker": "TSM",
     "relation_type": "supplier"},
    {"name": "Arista Networks, Inc.", "ticker": "ANET", "relation_type": "adjacent"},
]


async def run_scan() -> tuple[int | None, float, dict[str, float]]:
    body = {
        "company_name": "NVIDIA",
        "company_ticker": "NVDA",
        "intensity": "low",
        "custom_keywords": [],
        "additional_companies": ADDITIONAL_COMPANIES,
        # H6: skip ecosystem_agent, use picks as the entire ecosystem.
        "use_picker_only": True,
    }
    started = time.time()
    phase_marks: dict[str, float] = {}
    db_scan_id: int | None = None
    n_company_results = 0
    n_narratives = 0

    print(f"POST /api/scan  primary=NVIDIA + {len(ADDITIONAL_COMPANIES)} peers", flush=True)
    print("-" * 70, flush=True)

    async with httpx.AsyncClient(timeout=httpx.Timeout(7200.0)) as client:
        async with client.stream(
            "POST",
            "http://127.0.0.1:8000/api/scan",
            json=body,
            headers={"Accept": "text/event-stream"},
        ) as resp:
            resp.raise_for_status()
            event_name = "message"
            async for raw_line in resp.aiter_lines():
                if not raw_line:
                    continue
                if raw_line.startswith("event:"):
                    event_name = raw_line[6:].strip()
                elif raw_line.startswith("data:"):
                    elapsed = time.time() - started
                    data_str = raw_line[5:].strip()
                    try:
                        data = json.loads(data_str)
                    except Exception:
                        data = {}
                    if event_name == "scan_started":
                        db_scan_id = data.get("db_scan_id")
                        print(f"[{elapsed:7.1f}s] scan_started db_scan_id={db_scan_id}", flush=True)
                    elif event_name == "phase":
                        phase = data.get("phase", "?")
                        phase_marks[phase] = elapsed
                        print(f"[{elapsed:7.1f}s] phase={phase}", flush=True)
                    elif event_name == "scrape_done":
                        print(f"[{elapsed:7.1f}s] scrape_done {data.get('progress', '?')} "
                              f"{data.get('company_name', '?')} "
                              f"results={data.get('result_count', '?')} "
                              f"cache={data.get('from_cache', '?')}", flush=True)
                    elif event_name == "company_result":
                        n_company_results += 1
                        print(f"[{elapsed:7.1f}s] company_result #{n_company_results} "
                              f"{data.get('company_name', '?')}", flush=True)
                        # Safety: per user request, abort if company count
                        # ever exceeds 10 — that means a regression in H6/H7
                        # let the ecosystem balloon.
                        if n_company_results > 10:
                            print(f"[{elapsed:7.1f}s] ABORT — company_result count "
                                  f"exceeded 10. Probable regression in H6/H7.", flush=True)
                            return db_scan_id, elapsed, phase_marks
                    elif event_name == "narrative":
                        n_narratives += 1
                        print(f"[{elapsed:7.1f}s] narrative {data.get('company_name', '?')}", flush=True)
                    elif event_name == "derived_plays":
                        n = len((data or {}).get("derived", []) or [])
                        print(f"[{elapsed:7.1f}s] derived_plays count={n}", flush=True)
                    elif event_name == "peer_exposures":
                        n = len(data or {})
                        print(f"[{elapsed:7.1f}s] peer_exposures count={n}", flush=True)
                    elif event_name == "complete":
                        print(f"[{elapsed:7.1f}s] complete db_scan_id={data.get('db_scan_id')} "
                              f"signals={data.get('total_signals')}", flush=True)
                        return db_scan_id, elapsed, phase_marks
                    elif event_name == "error":
                        print(f"[{elapsed:7.1f}s] ERROR phase={data.get('phase')} "
                              f"msg={(data.get('message') or '')[:120]}", flush=True)

    return db_scan_id, time.time() - started, phase_marks


async def verify_db(db_scan_id: int) -> dict[str, int]:
    """Count the rows the scan should have written."""
    async with SessionLocal() as s:
        scan = (await s.execute(select(Scan).where(Scan.id == db_scan_id))).scalar_one_or_none()
        if scan is None:
            return {"scan_row_exists": 0}
        counts: dict[str, int] = {
            "scan_row_exists": 1,
            "scan_status": 1 if scan.status == "completed" else 0,
            "scan_has_summary": 1 if scan.summary else 0,
            "scan_has_narratives": len(scan.narratives or {}),
            "scan_has_derived_plays": len((scan.derived_plays or {}).get("derived", []) or []),
            "scan_has_peer_exposures": len(scan.peer_exposures or {}),
            "company_scans": int((await s.execute(
                select(func.count(CompanyScan.id)).where(CompanyScan.scan_id == db_scan_id)
            )).scalar() or 0),
            "news_items": int((await s.execute(
                select(func.count(NewsItem.id)).where(NewsItem.scan_id == db_scan_id)
            )).scalar() or 0),
            "bottlenecks": int((await s.execute(
                select(func.count(Bottleneck.id)).where(Bottleneck.scan_id == db_scan_id)
            )).scalar() or 0),
            "company_exposures": int((await s.execute(
                select(func.count(CompanyExposure.id)).where(CompanyExposure.scan_id == db_scan_id)
            )).scalar() or 0),
            "derived_exposures": int((await s.execute(
                select(func.count(DerivedExposure.id)).where(DerivedExposure.scan_id == db_scan_id)
            )).scalar() or 0),
        }
        return counts


async def main() -> None:
    db_scan_id, total_elapsed, phase_marks = await run_scan()
    print("-" * 70, flush=True)
    print(f"SCAN COMPLETE in {total_elapsed:.1f}s ({total_elapsed/60:.1f} min)", flush=True)
    print("", flush=True)
    print("Phase timings:", flush=True)
    prev = 0.0
    for phase, mark in phase_marks.items():
        print(f"  {phase:18s} started at {mark:7.1f}s (took {mark - prev:6.1f}s since prev)", flush=True)
        prev = mark
    print("", flush=True)

    if db_scan_id is None:
        print("FAIL — no db_scan_id received from SSE", flush=True)
        return

    counts = await verify_db(db_scan_id)
    print(f"DB verification for db_scan_id={db_scan_id}:", flush=True)
    for k, v in counts.items():
        marker = "✓" if v > 0 else "✗"
        print(f"  {marker} {k:30s} = {v}", flush=True)

    if all(counts.values()):
        print("\nALL DB CHECKS PASS — H2 persistence working end-to-end.", flush=True)
    else:
        empties = [k for k, v in counts.items() if not v]
        print(f"\nFAIL — these counts are zero: {empties}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
