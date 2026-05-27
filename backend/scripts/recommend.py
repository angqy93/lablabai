"""Generate per-company recommendations for the primary's ecosystem and
persist into the recommendations table.

Idempotent: uses ON CONFLICT-style logic — if a (scan_id, company_id) row
already exists, we replace it.

Usage:
    uv run python -m scripts.recommend NVIDIA
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from sqlalchemy import delete, desc, select

from app.agents.agent import recommendation_agent
from app.db.engine import SessionLocal
from app.db.models import (
    Company,
    CompanyExposure,
    CompanyScan,
    EcosystemEdge,
    Recommendation,
    Scan,
)
from app.db.repositories import find_company_by_name_or_alias
from app.services.pipeline import _parse_json, _run_agent_once

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


VALID_VERDICTS = {"BUY", "ACCUMULATE", "HOLD", "REDUCE", "AVOID"}
VALID_HORIZONS = {"<30d", "30-90d", "90d-1y", ">1y"}


def _build_user_msg(
    *,
    company_name: str,
    ticker: str | None,
    company_signals: list[dict[str, Any]],
    ecosystem_headline: str,
    key_risks: list[str],
    key_opps: list[str],
    exposure: CompanyExposure | None,
    relation_type: str | None,
    primary_name: str | None,
) -> str:
    lines: list[str] = []
    lines.append(f"Company: {company_name}")
    lines.append(f"Ticker:  {ticker or 'N/A'}")
    lines.append("")

    if exposure is not None:
        lines.append("=== Read-across to primary ===")
        lines.append(
            f"Primary: {primary_name}"
            f"  ·  Relation: {relation_type or 'unknown'}"
            f"  ·  Exposure: {exposure.exposure_type}"
            f"  ·  Severity: {exposure.severity}"
        )
        lines.append(f"Reasoning: {exposure.reasoning or ''}")
        lines.append("")

    lines.append("=== Ecosystem context ===")
    lines.append(f"Headline: {ecosystem_headline}")
    if key_opps:
        lines.append("Top opportunities:")
        for o in key_opps[:5]:
            lines.append(f"  · {o}")
    if key_risks:
        lines.append("Top risks:")
        for r in key_risks[:5]:
            lines.append(f"  · {r}")
    lines.append("")

    lines.append("=== Company signals ===")
    if not company_signals:
        lines.append("(no extracted signals)")
    else:
        for s in company_signals:
            lid = s.get("lens_id", "?")
            dirn = s.get("direction", "?")
            conf = s.get("confidence", 0)
            lines.append(
                f"[{lid}] {s.get('headline','')} "
                f"[dir={dirn}, conf={conf:.2f}]"
            )
            if s.get("detail"):
                lines.append(f"   {s['detail']}")
    return "\n".join(lines)


def _normalise(payload: dict[str, Any]) -> dict[str, Any]:
    verdict = (payload.get("verdict") or "").upper()
    if verdict not in VALID_VERDICTS:
        verdict = "HOLD"
    horizon = payload.get("time_horizon")
    if horizon not in VALID_HORIZONS:
        horizon = "30-90d"
    conviction = payload.get("conviction")
    if not isinstance(conviction, (int, float)):
        conviction = 0.5
    conviction = max(0.0, min(1.0, float(conviction)))

    def _num(v):
        if isinstance(v, (int, float)):
            return float(v)
        return None

    drivers = payload.get("key_drivers") or []
    risks = payload.get("key_risks") or []
    if not isinstance(drivers, list):
        drivers = []
    if not isinstance(risks, list):
        risks = []

    return {
        "verdict": verdict,
        "conviction": conviction,
        "time_horizon": horizon,
        "target_price": _num(payload.get("target_price")),
        "stop_price": _num(payload.get("stop_price")),
        "thesis": (payload.get("thesis") or "").strip()[:2000],
        "key_drivers": [str(d)[:200] for d in drivers[:5]],
        "key_risks": [str(r)[:200] for r in risks[:5]],
    }


async def main(primary_name: str) -> None:
    print(f"Generating recommendations for primary='{primary_name}'...")

    async with SessionLocal() as session:
        primary = await find_company_by_name_or_alias(session, primary_name)
        if primary is None:
            print(f"  primary '{primary_name}' not in DB. Abort.")
            return

        # Latest completed scan.
        scan = (
            await session.execute(
                select(Scan)
                .where(
                    Scan.primary_id == primary.id, Scan.status == "completed"
                )
                .order_by(desc(Scan.completed_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if scan is None:
            print("  no completed scan for primary. Run synthesize_scan first.")
            return
        scan_id = scan.id
        summary = scan.summary or {}
        ecosystem_headline = summary.get("headline") or ""
        key_opps = summary.get("key_opportunities") or []
        key_risks = summary.get("key_risks") or []

        # All companies = primary + ecosystem peers.
        eco_rows = (
            await session.execute(
                select(Company, EcosystemEdge.relation_type)
                .join(EcosystemEdge, EcosystemEdge.related_id == Company.id)
                .where(EcosystemEdge.primary_id == primary.id)
            )
        ).all()
        peers = [(co, rel) for co, rel in eco_rows]
        all_companies: list[tuple[Company, str | None]] = [
            (primary, "primary")
        ] + peers

        # Exposures by company_id.
        exp_rows = (
            await session.execute(
                select(CompanyExposure).where(CompanyExposure.scan_id == scan_id)
            )
        ).scalars().all()
        exposures_by_company = {e.company_id: e for e in exp_rows}

        # Clear any existing recommendations for this scan so the script is
        # safely re-runnable.
        await session.execute(
            delete(Recommendation).where(Recommendation.scan_id == scan_id)
        )
        await session.commit()

    print(f"  iterating {len(all_companies)} companies...")

    for co, rel in all_companies:
        async with SessionLocal() as session:
            latest = (
                await session.execute(
                    select(CompanyScan)
                    .where(CompanyScan.company_id == co.id)
                    .order_by(desc(CompanyScan.cached_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            company_signals = latest.extracted_signals if latest else []

        exposure = exposures_by_company.get(co.id)
        user_msg = _build_user_msg(
            company_name=co.name,
            ticker=co.ticker,
            company_signals=company_signals,
            ecosystem_headline=ecosystem_headline,
            key_risks=key_risks,
            key_opps=key_opps,
            exposure=exposure,
            relation_type=rel if rel != "primary" else None,
            primary_name=primary_name if rel != "primary" else None,
        )
        raw = await _run_agent_once(recommendation_agent, user_msg)
        parsed = _parse_json(raw)
        if not parsed:
            print(f"  - {co.name}: parse failed, skipping")
            continue
        norm = _normalise(parsed)

        async with SessionLocal() as session:
            session.add(
                Recommendation(
                    scan_id=scan_id,
                    company_id=co.id,
                    verdict=norm["verdict"],
                    conviction=norm["conviction"],
                    time_horizon=norm["time_horizon"],
                    target_price=norm["target_price"],
                    stop_price=norm["stop_price"],
                    thesis=norm["thesis"],
                    key_drivers=norm["key_drivers"],
                    key_risks=norm["key_risks"],
                )
            )
            await session.commit()
        print(
            f"  + {co.name}: {norm['verdict']}  "
            f"conv={norm['conviction']:.2f}  "
            f"horizon={norm['time_horizon']}"
        )


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "NVIDIA"
    asyncio.run(main(name))
