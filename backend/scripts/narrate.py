"""Replace each company_scans.summary_cards with the narrative_agent's
richer hook + narrative + why_it_matters + citations payload.

Idempotent. Skips companies with no extracted_signals.

Usage:
    uv run python -m scripts.narrate                 # all companies
    uv run python -m scripts.narrate NVIDIA          # just one
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from sqlalchemy import desc, select

from app.agents.agent import narrative_agent
from app.db.engine import SessionLocal
from app.db.models import Company, CompanyScan, NewsItem
from app.db.repositories import find_company_by_name_or_alias
from app.services.pipeline import _parse_json, _run_agent_once

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _normalise(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}

    bullets = payload.get("news_summary") or []
    out["news_summary"] = []
    if isinstance(bullets, list):
        for b in bullets[:3]:
            if isinstance(b, dict):
                out["news_summary"].append(
                    {
                        "text": str(b.get("text", ""))[:300],
                        "source_urls": [str(u)[:500] for u in (b.get("source_urls") or [])[:3]],
                    }
                )
            elif isinstance(b, str):
                out["news_summary"].append({"text": b[:300], "source_urls": []})

    def _card(name: str) -> dict[str, Any] | None:
        c = payload.get(name)
        if not isinstance(c, dict):
            return None
        return {
            "hook":             str(c.get("hook", ""))[:120],
            "narrative":        str(c.get("narrative", ""))[:1500],
            "why_it_matters":   str(c.get("why_it_matters", ""))[:400],
            "source_urls":      [str(u)[:500] for u in (c.get("source_urls") or [])[:4]],
            "supporting_signal_ids": [
                str(s)[:40] for s in (c.get("supporting_signal_ids") or [])[:4]
            ],
        }

    out["opportunity"] = _card("opportunity")
    out["risk"] = _card("risk")
    return out


def _build_user_msg(
    *,
    company: Company,
    extracted: list[dict[str, Any]],
    news_rows: list[NewsItem],
) -> str:
    lines: list[str] = []
    lines.append(f"Company: {company.name}")
    lines.append(f"Ticker:  {company.ticker or 'N/A'}")
    lines.append("")

    # Top 8 fact signals (exclude social lens).
    facts = [
        s for s in extracted
        if (s.get("lens_id") or "").lower() != "social"
    ]
    facts.sort(
        key=lambda s: (s.get("confidence") or 0)
        * (s.get("source_credibility") or 0.5),
        reverse=True,
    )
    lines.append("=== Top extracted signals (fact lenses) ===")
    if not facts:
        lines.append("(none)")
    else:
        for s in facts[:8]:
            urls = (s.get("source_urls") or [])[:2]
            lines.append(
                f"[{s.get('lens_id','?')}] {s.get('signal_id','?')}: "
                f"{s.get('headline','')} "
                f"[dir={s.get('direction','?')}, conf={s.get('confidence',0):.2f}]"
            )
            if s.get("detail"):
                lines.append(f"   {s['detail']}")
            if urls:
                lines.append(f"   urls: {', '.join(urls)}")

    # Top 8 news items.
    lines.append("")
    lines.append("=== Top news (fact-class items) ===")
    if not news_rows:
        lines.append("(none)")
    else:
        for n in news_rows[:8]:
            lines.append(
                f"[{n.source_class}] {n.source or 'src'}: {n.headline} (url: {n.url})"
            )
    return "\n".join(lines)


async def main(only: str | None = None) -> None:
    async with SessionLocal() as session:
        if only:
            co = await find_company_by_name_or_alias(session, only)
            if co is None:
                print(f"'{only}' not found")
                return
            companies = [co]
        else:
            companies = list(
                (
                    await session.execute(select(Company).order_by(Company.name))
                ).scalars().all()
            )

    print(f"Narrating {len(companies)} companies...")

    for co in companies:
        async with SessionLocal() as session:
            cs = (
                await session.execute(
                    select(CompanyScan)
                    .where(CompanyScan.company_id == co.id)
                    .order_by(desc(CompanyScan.cached_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            if cs is None:
                print(f"  - {co.name}: no scan data, skip")
                continue

            news_stmt = (
                select(NewsItem)
                .where(
                    NewsItem.company_id == co.id,
                    NewsItem.source_class.in_(("news", "analyst", "filing")),
                )
                .order_by(desc(NewsItem.importance_score))
                .limit(8)
            )
            news_rows = list((await session.execute(news_stmt)).scalars().all())

            extracted = cs.extracted_signals or []
            if not extracted and not news_rows:
                print(f"  - {co.name}: no inputs, skip")
                continue

            user_msg = _build_user_msg(
                company=co, extracted=extracted, news_rows=news_rows
            )

        raw = await _run_agent_once(narrative_agent, user_msg)
        parsed = _parse_json(raw)
        if not parsed:
            print(f"  ! {co.name}: parse failed, leaving existing summary_cards alone")
            continue
        norm = _normalise(parsed)

        async with SessionLocal() as session:
            cs2 = (
                await session.execute(
                    select(CompanyScan).where(CompanyScan.id == cs.id)
                )
            ).scalar_one()
            cs2.summary_cards = norm
            session.add(cs2)
            await session.commit()
        opp_hook = (norm.get("opportunity") or {}).get("hook", "")[:40]
        risk_hook = (norm.get("risk") or {}).get("hook", "")[:40]
        print(f"  + {co.name}: opp='{opp_hook}' risk='{risk_hook}'")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(main(name))
