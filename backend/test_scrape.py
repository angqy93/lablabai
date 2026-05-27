"""Test scraper — tries every source type to verify Bright Data connectivity.

Usage:
    uv run python test_scrape.py
    uv run python test_scrape.py --source serp_news
    uv run python test_scrape.py --source browser
    uv run python test_scrape.py --source all
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from urllib.parse import quote_plus

import httpx
from dotenv import load_dotenv

load_dotenv()

# ── Config from .env ──
API_KEY = os.getenv("BRIGHT_DATA_API_KEY", "")
SERP_ZONE = os.getenv("BRIGHT_DATA_SERP_ZONE", "serp_api1")
BROWSER_WSS = os.getenv("BRIGHT_DATA_BROWSER_WSS", "")
API_URL = "https://api.brightdata.com/request"

TIMEOUT = 60.0
BROWSER_TIMEOUT = 60_000  # ms


def headers():
    return {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }


def strip_html(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def print_result(name: str, ok: bool, length: int, preview: str, elapsed: float):
    status = "✅" if ok else "❌"
    print(f"\n{'='*70}")
    print(f"{status}  {name}")
    print(f"    Time: {elapsed:.1f}s | Content: {length:,} chars")
    print(f"    Preview: {preview[:200]}")
    print(f"{'='*70}")


# ---------------------------------------------------------------------------
# SERP API tests (Google search via REST)
# ---------------------------------------------------------------------------

async def test_serp_news():
    """SERP News: Google News search with 24h filter."""
    q = quote_plus('"NVIDIA" trending viral discussion')
    url = f"https://www.google.com/search?q={q}&tbm=nws&hl=en&gl=us&num=5&tbs=qdr:d"
    t0 = time.time()
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(API_URL, headers=headers(), json={
            "zone": SERP_ZONE, "url": url, "format": "raw",
        })
        resp.raise_for_status()
    text = strip_html(resp.text)
    print_result("SERP News (Google News 24h)", True, len(text), text, time.time() - t0)
    return True


async def test_serp_web():
    """SERP Web: regular Google search."""
    q = quote_plus('site:reddit.com "NVIDIA"')
    url = f"https://www.google.com/search?q={q}&hl=en&gl=us&num=5"
    t0 = time.time()
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(API_URL, headers=headers(), json={
            "zone": SERP_ZONE, "url": url, "format": "raw",
        })
        resp.raise_for_status()
    text = strip_html(resp.text)
    print_result("SERP Web (Google Web)", True, len(text), text, time.time() - t0)
    return True


async def test_serp_site(site_name: str, query: str):
    """SERP Web with site: filter."""
    q = quote_plus(query)
    url = f"https://www.google.com/search?q={q}&hl=en&gl=us&num=5"
    t0 = time.time()
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(API_URL, headers=headers(), json={
            "zone": SERP_ZONE, "url": url, "format": "raw",
        })
        resp.raise_for_status()
    text = strip_html(resp.text)
    print_result(f"SERP site:{site_name}", True, len(text), text, time.time() - t0)
    return True


# ---------------------------------------------------------------------------
# Scraping Browser tests (Playwright over CDP)
# ---------------------------------------------------------------------------

def _browser_fetch(url: str, label: str) -> tuple[bool, str, float]:
    """Sync Playwright fetch via Bright Data Scraping Browser."""
    from playwright.sync_api import sync_playwright

    t0 = time.time()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(BROWSER_WSS)
            try:
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=BROWSER_TIMEOUT)
                try:
                    page.wait_for_load_state("networkidle", timeout=15_000)
                except Exception:
                    pass
                html = page.content()
                text = strip_html(html)
            finally:
                browser.close()
        elapsed = time.time() - t0
        print_result(f"Browser: {label}", True, len(text), text, elapsed)
        return True, text, elapsed
    except Exception as exc:
        elapsed = time.time() - t0
        print_result(f"Browser: {label}", False, 0, str(exc), elapsed)
        return False, str(exc), elapsed


# ---------------------------------------------------------------------------
# All test cases
# ---------------------------------------------------------------------------

SERP_TESTS = {
    "serp_news": ("SERP News (Google News 24h)", test_serp_news),
    "serp_web": ("SERP Web (Google Web)", test_serp_web),
}

SERP_SITE_TESTS = {
    "reddit": ('site:reddit.com "NVIDIA"',),
    "x_twitter": ('site:x.com "NVIDIA"',),
    "youtube": ('site:youtube.com "NVIDIA" analysis',),
    "stocktwits": ('site:stocktwits.com "NVDA"',),
    "hackernews": ('site:news.ycombinator.com "NVIDIA"',),
    "tipranks": ('site:tipranks.com "NVDA"',),
    "seekingalpha": ('site:seekingalpha.com "NVIDIA" earnings',),
    "semianalysis": ('"NVIDIA" site:semianalysis.com',),
    "trendforce": ('"NVIDIA" site:trendforce.com',),
    "linkedin_jobs": ('site:linkedin.com/jobs "NVIDIA"',),
    "glassdoor": ('site:glassdoor.com "NVIDIA" reviews',),
    "blind": ('site:teamblind.com "NVIDIA"',),
    "jobstreet": ('site:jobstreet.com "NVIDIA"',),
    "yahoo_finance": ('site:finance.yahoo.com "NVDA"',),
}

BROWSER_TESTS = {
    "x_live": (
        "https://x.com/search?q=NVIDIA&src=typed_query&f=live",
        "X/Twitter live search",
    ),
    "reddit_live": (
        "https://www.reddit.com/search/?q=NVIDIA&sort=new",
        "Reddit live search",
    ),
    "linkedin_posts": (
        "https://www.linkedin.com/search/results/content/?keywords=NVIDIA&datePosted=past24h&sortBy=date_posted",
        "LinkedIn posts (24h)",
    ),
    "linkedin_jobs": (
        "https://www.linkedin.com/jobs/search/?keywords=NVIDIA&f_TPR=r86400",
        "LinkedIn jobs (24h)",
    ),
    "glassdoor": (
        "https://www.glassdoor.com/Search/results.htm?keyword=NVIDIA",
        "Glassdoor company search",
    ),
    "yahoo_quote": (
        "https://finance.yahoo.com/quote/NVDA/",
        "Yahoo Finance quote page",
    ),
}


async def run_serp_tests():
    """Run all SERP API tests."""
    print("\n" + "=" * 70)
    print("  SERP API TESTS (Google search via Bright Data REST)")
    print("=" * 70)

    results = {}

    # Basic SERP
    for key, (label, func) in SERP_TESTS.items():
        try:
            ok = await func()
            results[key] = ok
        except Exception as exc:
            print_result(label, False, 0, str(exc), 0)
            results[key] = False

    # Site-specific SERP
    for site, (query,) in SERP_SITE_TESTS.items():
        try:
            ok = await test_serp_site(site, query)
            results[f"site:{site}"] = ok
        except Exception as exc:
            print_result(f"SERP site:{site}", False, 0, str(exc), 0)
            results[f"site:{site}"] = False

    return results


def run_browser_tests():
    """Run all Scraping Browser tests (Playwright CDP)."""
    print("\n" + "=" * 70)
    print("  SCRAPING BROWSER TESTS (Playwright via Bright Data CDP)")
    print("=" * 70)

    results = {}
    for key, (url, label) in BROWSER_TESTS.items():
        ok, _, _ = _browser_fetch(url, label)
        results[f"browser:{key}"] = ok

    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main():
    parser = argparse.ArgumentParser(description="Test Bright Data scraping sources")
    parser.add_argument(
        "--source",
        choices=["all", "serp_news", "serp_web", "serp_sites", "browser"],
        default="all",
        help="Which sources to test (default: all)",
    )
    args = parser.parse_args()

    print(f"\n🔍 ConstraintAlpha Scrape Test")
    print(f"   API Key: {API_KEY[:8]}...")
    print(f"   SERP Zone: {SERP_ZONE}")
    print(f"   Browser WSS: {BROWSER_WSS[:50]}...")

    all_results = {}

    if args.source in ("all", "serp_news", "serp_web", "serp_sites"):
        serp_results = await run_serp_tests()
        all_results.update(serp_results)

    if args.source in ("all", "browser"):
        browser_results = run_browser_tests()
        all_results.update(browser_results)

    # ── Summary ──
    print("\n" + "=" * 70)
    print("  SUMMARY")
    print("=" * 70)
    passed = sum(1 for v in all_results.values() if v)
    failed = sum(1 for v in all_results.values() if not v)
    for name, ok in all_results.items():
        status = "✅" if ok else "❌"
        print(f"  {status}  {name}")
    print(f"\n  Total: {passed} passed, {failed} failed out of {len(all_results)}")

    if failed:
        print("\n  ⚠️  Failed sources will return empty results during scans.")
        print("     They won't crash the pipeline — just fewer signals for those lenses.")

    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
