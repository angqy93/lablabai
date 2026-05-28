"""Run propagation_agent for the primary's latest completed scan.

Reads top fact signals + known ecosystem + directory whitelist, asks the
LLM for second-order plays, validates the returned tickers against the
directory (drops hallucinations), persists into derived_exposures.

Usage:
    uv run python -m scripts.propagate NVIDIA
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from sqlalchemy import delete, desc, select

from app.agents.agent import propagation_agent
from app.db.engine import SessionLocal
from app.db.models import (
    Company,
    CompanyScan,
    DerivedExposure,
    Directory,
    EcosystemEdge,
    Scan,
)
from app.db.repositories import find_company_by_name_or_alias
from app.services.pipeline import _parse_json, _run_agent_once

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _build_user_msg(
    *,
    primary: Company,
    signals: list[dict[str, Any]],
    known_ecosystem: list[str],
    whitelist: list[tuple[str, str]],
) -> str:
    lines: list[str] = []
    lines.append(f"Primary: {primary.name} ({primary.ticker or 'N/A'})")
    lines.append("")
    lines.append("=== Top signals on primary ===")
    for s in signals:
        lines.append(
            f"[{s.get('lens_id','?')}] {s.get('signal_id','?')}: "
            f"{s.get('headline','')} [dir={s.get('direction','?')}, "
            f"conf={s.get('confidence',0):.2f}]"
        )
        if s.get("detail"):
            lines.append(f"   {s['detail']}")
    lines.append("")
    lines.append("=== Already-known ecosystem (EXCLUDE these from suggestions) ===")
    lines.append(", ".join(known_ecosystem) if known_ecosystem else "(none)")
    lines.append("")
    lines.append("=== Acceptable target tickers (whitelist; pick only from here) ===")
    # Compact: TICKER (Name); break into multiple lines.
    chunk = 8
    for i in range(0, len(whitelist), chunk):
        lines.append(
            "  " + " | ".join(f"{t} ({n[:30]})" for t, n in whitelist[i : i + chunk])
        )
    return "\n".join(lines)


async def main(primary_name: str) -> None:
    print(f"Propagating signals for primary={primary_name}...")
    async with SessionLocal() as session:
        primary = await find_company_by_name_or_alias(session, primary_name)
        if primary is None:
            print(f"  '{primary_name}' not found.")
            return

        scan = (
            await session.execute(
                select(Scan)
                .where(Scan.primary_id == primary.id, Scan.status == "completed")
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if scan is None:
            print("  no completed scan; run synthesize_scan first.")
            return

        # Primary's signals.
        cs = (
            await session.execute(
                select(CompanyScan)
                .where(CompanyScan.company_id == primary.id)
                .order_by(desc(CompanyScan.cached_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        signals = (cs.extracted_signals if cs else []) or []
        # Drop social-lens signals; focus on facts.
        signals = [
            s for s in signals
            if (s.get("lens_id") or "").lower() != "social"
        ]
        signals.sort(
            key=lambda s: (s.get("confidence") or 0)
            * (s.get("source_credibility") or 0.5),
            reverse=True,
        )
        signals = signals[:8]
        if not signals:
            print("  no fact signals to propagate.")
            return

        # Known ecosystem (1-hop names to exclude).
        eco_rows = (
            await session.execute(
                select(Company.name)
                .join(EcosystemEdge, EcosystemEdge.related_id == Company.id)
                .where(EcosystemEdge.primary_id == primary.id)
            )
        ).all()
        known = sorted({primary.name} | {r[0] for r in eco_rows})

        # Whitelist: curated directory tickers + everything currently in
        # `companies` table (already known to the system).
        wl_dir = (
            await session.execute(
                select(Directory.ticker, Directory.name)
                .where(Directory.is_curated == True)  # noqa: E712
                .order_by(Directory.ticker.asc())
            )
        ).all()
        wl_co = (
            await session.execute(
                select(Company.ticker, Company.name).where(Company.ticker.is_not(None))
            )
        ).all()
        whitelist_map: dict[str, str] = {}
        for t, n in wl_dir + wl_co:
            if not t:
                continue
            whitelist_map.setdefault(t.upper(), n)
        whitelist = sorted(whitelist_map.items())

    user_msg = _build_user_msg(
        primary=primary,
        signals=signals,
        known_ecosystem=known,
        whitelist=whitelist,
    )

    print(f"  calling propagation_agent (whitelist size {len(whitelist)})...")
    raw = await _run_agent_once(propagation_agent, user_msg)
    parsed = _parse_json(raw)
    if not parsed or not isinstance(parsed.get("derived"), list):
        print("  parse failed.")
        return

    candidates = parsed["derived"]
    print(f"  agent returned {len(candidates)} candidates")

    # F2: signal-id whitelist for hallucination rejection.
    input_signal_ids = {s.get("signal_id") for s in signals if s.get("signal_id")}

    accepted: list[dict] = []
    accepted_tickers: set[str] = set()
    known_set = {n.lower() for n in known}
    for cand in candidates:
        ticker = (cand.get("target_ticker") or "").upper()
        name = cand.get("target_name") or whitelist_map.get(ticker, "")
        if not ticker or ticker not in whitelist_map:
            print(f"    drop {ticker!r}: not in whitelist (hallucination)")
            continue
        if (name or "").lower() in known_set:
            print(f"    drop {ticker}: already in ecosystem")
            continue
        # F2: dedupe by target_ticker — keep the first occurrence.
        if ticker in accepted_tickers:
            print(f"    drop {ticker}: duplicate target_ticker (already accepted)")
            continue
        etype = cand.get("exposure_type")
        if etype not in ("beneficiary", "at_risk"):
            etype = "beneficiary"
        hops = cand.get("hops")
        if hops not in (1, 2):
            hops = 2
        sev = cand.get("severity")
        if not isinstance(sev, (int, float)):
            sev = 0.5
        conf = cand.get("confidence")
        if not isinstance(conf, (int, float)):
            conf = 0.5
        # F2: source_signal_id MUST be in the input set; otherwise null.
        raw_sid = cand.get("source_signal_id")
        if raw_sid and raw_sid not in input_signal_ids:
            print(f"    {ticker}: rejecting fabricated source_signal_id={raw_sid!r}")
            raw_sid = None
        accepted.append({
            "ticker": ticker,
            "name": name or whitelist_map.get(ticker, ticker),
            "exposure_type": etype,
            "hops": int(hops),
            "severity": float(max(0, min(1, sev))),
            "confidence": float(max(0, min(1, conf))),
            "reasoning": (cand.get("reasoning") or "")[:1000],
            "source_signal_id": raw_sid,
        })
        accepted_tickers.add(ticker)

    async with SessionLocal() as session:
        # Replace existing rows for this scan.
        await session.execute(
            delete(DerivedExposure).where(DerivedExposure.scan_id == scan.id)
        )

        # Resolve any whitelist ticker that already exists as a Company row.
        existing_by_ticker = {
            (t or "").upper(): cid
            for cid, t in (
                await session.execute(
                    select(Company.id, Company.ticker).where(Company.ticker.is_not(None))
                )
            ).all()
        }
        for a in accepted:
            session.add(
                DerivedExposure(
                    scan_id=scan.id,
                    source_signal_id=a["source_signal_id"],
                    target_company_id=existing_by_ticker.get(a["ticker"]),
                    target_ticker=a["ticker"],
                    target_name=a["name"],
                    exposure_type=a["exposure_type"],
                    hops=a["hops"],
                    severity=a["severity"],
                    confidence=a["confidence"],
                    reasoning=a["reasoning"],
                )
            )
        await session.commit()
    print(f"  persisted {len(accepted)} derived plays for scan #{scan.id}.")
    for a in accepted:
        print(f"    + {a['ticker']:8s} {a['exposure_type']:12s}  {a['name'][:40]}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "NVIDIA"))
