"""Run coordinator synthesis on existing extracted_signals and persist
scans + bottlenecks + company_exposures.

The /api/scan SSE pipeline emits synthesis but doesn't persist it. Until that
gets wired in, this script materialises the artefacts the dashboard needs
(bottlenecks list, company_exposures) from data that's already in the DB.

Idempotent: each run creates a fresh scans row plus its bottleneck + exposure
rows. The latest row wins for the dashboard.

Usage:
    uv run python -m scripts.synthesize_scan NVIDIA
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.db.models import (
    Bottleneck as BottleneckRow,
    Company,
    CompanyExposure as CompanyExposureRow,
    CompanyScan,
    Scan,
)
from app.db.repositories import find_company_by_name_or_alias
from app.services.pipeline import reinforce_signals, synthesize_summary

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# Lens → tier mapping (must match LENS_TIER from schemas.py).
LENS_TIER = {
    "social": "early", "sentiment": "early", "insider": "early",
    "technical": "confirm", "pricing": "confirm", "competitive": "confirm", "workforce": "confirm",
    "financial": "structural", "macro": "structural",
}


def _flat_to_nested(flat_signals: list[dict], company_name: str) -> dict:
    """Convert the flat extracted_signals list back to the nested lens form
    synthesize_summary expects."""
    by_lens: dict[str, list[dict]] = {}
    for s in flat_signals:
        lid = s.get("lens_id", "unknown")
        by_lens.setdefault(lid, []).append(s)

    lenses = []
    for lid, sigs in by_lens.items():
        lenses.append({
            "lens_id": lid,
            "tier": LENS_TIER.get(lid, "confirm"),
            "signals": sigs,
            "signal_count": len(sigs),
        })

    return {"company_name": company_name, "lenses": lenses}


async def main(primary_name: str) -> None:
    print(f"Synthesising scan for primary='{primary_name}'...")

    # 1. Load every company in the ecosystem + their latest extracted_signals.
    async with SessionLocal() as session:
        primary = await find_company_by_name_or_alias(session, primary_name)
        if primary is None:
            print(f"  primary '{primary_name}' not in DB. Abort.")
            return
        primary_id = primary.id

        from app.db.models import EcosystemEdge

        # Get the related companies via ecosystem_edges.
        eco_stmt = (
            select(Company, EcosystemEdge.relation_type)
            .join(EcosystemEdge, EcosystemEdge.related_id == Company.id)
            .where(EcosystemEdge.primary_id == primary_id)
        )
        eco_rows = (await session.execute(eco_stmt)).all()
        related_companies = [(c, rt) for c, rt in eco_rows]

        # Build the full universe: primary + ecosystem.
        all_companies = [primary] + [c for c, _ in related_companies]
        company_name_to_id = {c.name: c.id for c in all_companies}

        # Pull latest CompanyScan rows.
        all_company_signals: list[dict] = []
        signal_count_total = 0
        for c in all_companies:
            stmt = (
                select(CompanyScan)
                .where(CompanyScan.company_id == c.id)
                .order_by(CompanyScan.cached_at.desc())
                .limit(1)
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is None or not row.extracted_signals:
                continue
            all_company_signals.append(
                _flat_to_nested(row.extracted_signals, c.name)
            )
            signal_count_total += len(row.extracted_signals)

    if not all_company_signals:
        print("  no signals to synthesise. Abort.")
        return
    print(f"  loaded {len(all_company_signals)} companies, "
          f"{signal_count_total} signals")

    # 2. Reinforce (deterministic).
    reinforcement = reinforce_signals(all_company_signals)
    contradictions = reinforcement["contradictions"]
    corroborations = reinforcement["corroborations"]
    print(f"  reinforced: {len(corroborations)} corroborations, "
          f"{len(contradictions)} contradictions")

    # 3. Synthesise via coordinator agent.
    print("  calling coordinator_agent...")
    summary = await synthesize_summary(
        all_company_signals,
        contradictions=contradictions,
        corroborations=corroborations,
    )

    if "raw_output" in summary and summary.get("headline") == "Analysis complete":
        print("  WARN: coordinator parse failed — persisting raw output anyway.")

    headline = (summary.get("headline") or "")[:200]
    print(f"  synthesis headline: {headline!r}")
    print(f"  bottlenecks: {len(summary.get('bottlenecks', []))}, "
          f"exposures: {len(summary.get('exposures', []))}")

    # 4. Persist scans + bottlenecks + company_exposures.
    async with SessionLocal() as session:
        scan = Scan(
            primary_id=primary_id,
            intensity="low",
            status="completed",
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            summary=summary,
            contradictions=contradictions,
            corroborations=[
                {"a": c["a"], "b": c["b"], "boost": c["boost"]}
                for c in corroborations
            ],
        )
        session.add(scan)
        await session.flush()
        scan_id = scan.id

        for b in summary.get("bottlenecks", []):
            session.add(
                BottleneckRow(
                    scan_id=scan_id,
                    layer=b.get("layer"),
                    description=b.get("description"),
                    severity=b.get("severity"),
                    trend=b.get("trend"),
                    supporting_signals=b.get("supporting_signals") or [],
                    confidence=b.get("confidence"),
                )
            )

        for e in summary.get("exposures", []):
            # Resolve company_name → company_id by alias-aware lookup.
            exposure_company = e.get("company_name")
            if not exposure_company:
                continue
            cid = company_name_to_id.get(exposure_company)
            if cid is None:
                resolved = await find_company_by_name_or_alias(
                    session, exposure_company
                )
                if resolved is None:
                    print(f"    skip exposure for unknown company "
                          f"'{exposure_company}'")
                    continue
                cid = resolved.id
            session.add(
                CompanyExposureRow(
                    scan_id=scan_id,
                    company_id=cid,
                    exposure_type=e.get("exposure_type"),
                    severity=e.get("severity"),
                    reasoning=e.get("reasoning"),
                )
            )

        await session.commit()
        print(f"  persisted scan_id={scan_id}")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "NVIDIA"
    asyncio.run(main(name))
