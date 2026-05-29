"""Derive dashboard summary cards from cached extracted signals.

Pure function over a list of flat signal dicts (each with lens_id baked in).
Used by GET /api/summary/{company}.
"""

from __future__ import annotations

from typing import Any

# Mirrors news_ranker.LEGACY_LENS_TO_NEW — kept inline to avoid circular imports.
_LEGACY_LENS_TO_NEWS: dict[str, str] = {
    "social": "social",
    "sentiment": "news",
    "insider": "news",
    "news": "news",
    "technical": "industry",
    "pricing": "industry",
    "competitive": "industry",
    "industry": "industry",
    "financial": "fundamentals",
    "fundamentals": "fundamentals",
    "macro": "context",
    "workforce": "context",
    "context": "context",
}


def _canonical_lens(lens_id: str | None) -> str:
    raw = (lens_id or "").lower()
    return _LEGACY_LENS_TO_NEWS.get(raw, raw)


def _score(signal: dict[str, Any]) -> float:
    conf = float(signal.get("confidence") or 0.0)
    cred = float(signal.get("source_credibility") or 0.5)
    return conf * cred


def _label_confidence(conf: float) -> str:
    if conf >= 0.8:
        return "High confidence"
    if conf >= 0.65:
        return "Moderate confidence"
    return "Watch list"


def _title_case_type(signal_type: str | None) -> str:
    if not signal_type:
        return "Signal"
    return signal_type.replace("_", " ").title()


def build_summary(
    *,
    company_name: str,
    ticker: str | None,
    extracted_signals: list[dict[str, Any]],
) -> dict[str, Any]:
    ranked = sorted(extracted_signals, key=_score, reverse=True)

    # News Summary: top 3 headlines from the "news" lens only.
    news_ranked = [
        s for s in ranked
        if _canonical_lens(s.get("lens_id")) == "news"
    ]
    news_summary = [
        s.get("headline", "").strip() for s in news_ranked[:3] if s.get("headline")
    ]
    while len(news_summary) < 3:
        news_summary.append("")

    # Opportunity / Risk: best positive / negative signal across ALL lenses.
    positives = [s for s in extracted_signals if s.get("direction") == "positive"]
    negatives = [s for s in extracted_signals if s.get("direction") == "negative"]
    positives.sort(key=lambda s: float(s.get("confidence") or 0.0), reverse=True)
    negatives.sort(key=lambda s: float(s.get("confidence") or 0.0), reverse=True)

    opportunity = None
    if positives:
        top = positives[0]
        opportunity = {
            "title": _title_case_type(top.get("signal_type")),
            "headline": top.get("headline", ""),
            "detail": top.get("detail", ""),
            "upside_label": _label_confidence(float(top.get("confidence") or 0.0)),
        }

    risk = None
    if negatives:
        top = negatives[0]
        risk = {
            "title": _title_case_type(top.get("signal_type")),
            "headline": top.get("headline", ""),
            "detail": top.get("detail", ""),
            "severity_label": _label_confidence(float(top.get("confidence") or 0.0)),
        }

    return {
        "company_name": company_name,
        "ticker": ticker,
        "news_summary": news_summary,
        "opportunity": opportunity,
        "risk": risk,
    }
