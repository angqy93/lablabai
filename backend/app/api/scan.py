"""FastAPI router — adaptive pipeline with SSE streaming.

Flow:
  Phase 1:   Ecosystem discovery (1 LLM call)           → event:ecosystem
  Phase 2:   Parallel scraping (no LLM)                  → event:scrape_done per company
  Phase 3:   Signal extraction (1 LLM call / company)    → event:company_result per company
  Phase 3.25 Cross-lens reinforcement (deterministic)     → event:reinforcement
  Phase 3.5: Agentic follow-up (multi-round, max 2)      → event:followup_plan, followup_result
  Phase 4:   Synthesis (1 LLM call)                      → event:summary
  Phase 4.5: Verification (1 LLM call)                   → event:verification
  Done                                                    → event:complete
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.core.config import settings
from app.models.schemas import ScanRequest
from app.services.cache import save_extracted_signals
from app.db.engine import SessionLocal
from app.db.repositories import (
    find_company_by_name_or_alias,
    upsert_schedule_config,
)
from app.services.pipeline import (
    MAX_FOLLOWUP_ROUNDS,
    decide_followups,
    discover_ecosystem,
    execute_followups,
    extract_mentioned_companies,
    extract_signals_for_company,
    find_derived_plays,
    find_peer_exposures,
    generate_narratives,
    reinforce_signals,
    scrape_all_companies,
    scrape_company,
    synthesize_summary,
    verify_summary,
)
from app.services.scan_persistence import (
    create_scan_row,
    finalize_scan_row,
    persist_narratives,
    persist_picker_ecosystem,
    persist_propagation,
    persist_synthesis,
    upsert_company_scan,
)
from app.services.dashboard_snapshot import build_dashboard_snapshot

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["scan"])


# --- M2 ---------------------------------------------------------------------
# Sanitise SSE error payloads. The wire goes to the browser; the log keeps
# the full message.
import re as _re

_SECRET_PATTERNS: tuple[_re.Pattern[str], ...] = (
    _re.compile(r"(?i)(password\s*=\s*)\S+"),
    _re.compile(r"(?i)(token\s*=\s*)\S+"),
    _re.compile(r"(?i)(api[_-]?key\s*=\s*)\S+"),
    _re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]+"),
    # connection-URL credentials: scheme://user:pw@host
    _re.compile(r"(?P<scheme>\w+://)[^:@/\s]+:[^@/\s]+@"),
)


def safe_error(exc: BaseException | str) -> str:
    """Return a wire-safe representation of an exception.

    - truncates to 200 chars
    - masks password=, token=, api_key=, Bearer ..., scheme://u:p@ host
    The full str(exc) still goes to the server log via the caller's
    logger.exception() — sanitisation is for the SSE stream only.
    """
    msg = str(exc) if not isinstance(exc, str) else exc
    msg = msg[:200]
    for pat in _SECRET_PATTERNS:
        if pat.groups and "scheme" in pat.groupindex:
            msg = pat.sub(lambda m: f"{m.group('scheme')}***:***@", msg)
        else:
            msg = pat.sub(lambda m: f"{m.group(1)}***", msg)
    return msg
# ---------------------------------------------------------------------------


def _sse(event_type: str, data: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# --- M3 rate limiter --------------------------------------------------------
# Sliding-window per-IP limiter. Pure-Python dict + deque, no slowapi dep.
import time as _time
from collections import deque as _deque

_RATE_WINDOW_SEC = 60.0
_rate_hits: dict[str, _deque] = {}
_rate_lock = asyncio.Lock()


async def _enforce_rate_limit(request: Request) -> None:
    limit = settings.rate_limit_scans_per_minute
    if limit <= 0:
        return  # disabled
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = _time.monotonic()
    cutoff = now - _RATE_WINDOW_SEC
    async with _rate_lock:
        dq = _rate_hits.setdefault(ip, _deque())
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= limit:
            oldest = dq[0]
            retry_after = max(1, int(round(_RATE_WINDOW_SEC - (now - oldest))))
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Too many scans from this IP — limit is "
                    f"{limit}/min. Retry in {retry_after}s."
                ),
                headers={"Retry-After": str(retry_after)},
            )
        dq.append(now)
# ---------------------------------------------------------------------------


@router.post("/scan")
async def trigger_scan(req: ScanRequest, request: Request = None):  # type: ignore[assignment]
    """Full scan pipeline with SSE streaming.

    `request` is optional so the in-process cron worker can call this
    function directly without manufacturing a FastAPI Request object.
    The rate-limit check is the only thing that needs request.client,
    so we skip it when there's no request — cron-fired scans are
    always trusted.

    SSE events:
      ecosystem       — {primary_company, competitors, ...}
      scrape_done     — {company_name, result_count, from_cache}
      company_result  — {company_name, lenses: [...]}
      reinforcement   — {corroborations, contradictions}
      followup_plan   — {deep_dives, new_searches, new_companies, round}
      followup_result — {deep_dives_completed, ...}
      summary         — {headline, key_risks, key_opportunities, ...}
      verification    — {verified, score, issues}
      complete        — {scan_id, total_signals, total_companies}
      error           — {phase, message}
    """

    # M3: per-IP sliding-window throttle. Raises 429 before the session
    # is opened. No-op when settings.rate_limit_scans_per_minute = 0 or
    # when called without an HTTP request (cron path).
    if request is not None:
        await _enforce_rate_limit(request)

    # L5a: lift the session out of stream() so safe_stream's finally
    # block can close it even when the inner generator is cancelled mid
    # flight (timeout, client disconnect). Without this, gen.aclose()
    # would tear down stream() at its current yield with no chance to
    # close session.
    session = SessionLocal()
    # Lifted to trigger_scan scope so safe_stream's finally can read it and
    # guarantee a terminal scan status even when the pipeline is torn down
    # mid-flight (client disconnect / cancellation) before reaching its tail.
    db_scan_id: int | None = None

    async def stream():
        # H2: long-lived session for the whole scan stream. Commit at each
        # phase boundary so partial progress survives.
        nonlocal session, db_scan_id
        sse_scan_id = str(uuid.uuid4())[:8]

        # ── Phase 1: Ecosystem ──
        yield _sse("phase", {"phase": "ecosystem", "message": "Discovering ecosystem..."})
        try:
            ecosystem = await discover_ecosystem(
                company_name=req.company_name,
                company_ticker=req.company_ticker,
                additional_companies=req.additional_companies or None,
                use_picker_only=req.use_picker_only,
            )
            # H2: now that we know the primary, look it up + create the Scan row.
            primary_co = await find_company_by_name_or_alias(
                session, req.company_name
            )
            primary_id = primary_co.id if primary_co else None
            scan_row = await create_scan_row(
                session, primary_id=primary_id, intensity=req.intensity
            )
            db_scan_id = scan_row.id
            # H11/H6: when use_picker_only, persist the user's picks as
            # EcosystemEdges so /api/ecosystem still has data to render.
            if req.use_picker_only and req.additional_companies and primary_id:
                try:
                    await persist_picker_ecosystem(
                        session,
                        primary_id=primary_id,
                        additional_companies=req.additional_companies,
                    )
                except (Exception, asyncio.CancelledError):
                    logger.exception("Persist picker ecosystem failed")
            # K1: auto-add primary to Peter's watchlist on scan launch.
            # Flips companies.cron_enabled=true so it shows up in
            # /api/watchlist, and upserts the daily ScheduleConfig so the
            # cron worker (K3) picks it up tomorrow.
            if primary_co is not None:
                primary_co.cron_enabled = True
                session.add(primary_co)
                try:
                    await upsert_schedule_config(
                        session, primary_id=primary_co.id, frequency_hours=24
                    )
                except (Exception, asyncio.CancelledError):
                    logger.exception("Upsert ScheduleConfig failed")

            # J7: snapshot the user's picker selection on the Scan row so the
            # dashboard sidebar + EcosystemMap can render the exact peer set
            # the user chose, even across browsers / sessions.
            if req.additional_companies and scan_row is not None:
                picker_sel: dict[str, list[str]] = {
                    "competitors": [],
                    "customers": [],
                    "suppliers": [],
                    "adjacent": [],
                }
                for c in req.additional_companies:
                    rel = c.relation_type or "adjacent"
                    bucket = (
                        "competitors" if rel == "competitor"
                        else "customers" if rel == "customer"
                        else "suppliers" if rel == "supplier"
                        else "adjacent"
                    )
                    picker_sel[bucket].append(c.name)
                scan_row.picker_selection = picker_sel
                session.add(scan_row)
            await session.commit()

            # G8: emit scan_started AFTER db row exists so dashboard can deep-link.
            yield _sse("scan_started", {
                "scan_id": sse_scan_id,
                "db_scan_id": db_scan_id,
                "company_name": req.company_name,
                "company_ticker": req.company_ticker,
                "intensity": req.intensity,
            })
            yield _sse("ecosystem", {
                "primary_company": ecosystem.primary_company.model_dump(),
                "competitors": [c.model_dump() for c in ecosystem.competitors],
                "customers": [c.model_dump() for c in ecosystem.customers],
                "suppliers": [c.model_dump() for c in ecosystem.suppliers],
                "adjacent": [c.model_dump() for c in ecosystem.adjacent],
                "total_companies": len(ecosystem.all_companies()),
            })
        except (Exception, asyncio.CancelledError) as exc:
            logger.exception("Ecosystem discovery failed")
            yield _sse("error", {"phase": "ecosystem", "message": safe_error(exc)})
            yield _sse("complete", {"scan_id": sse_scan_id, "status": "failed"})
            try:
                if db_scan_id is not None:
                    await finalize_scan_row(session, scan_id=db_scan_id, status="failed")
                    await session.commit()
            finally:
                await session.close()
            return

        all_companies = ecosystem.all_companies()

        # ── Phase 2: Parallel Scraping ──
        yield _sse("phase", {
            "phase": "scraping",
            "message": f"Scraping {len(all_companies)} companies...",
        })

        # R3: generate dynamic LLM queries for all companies in parallel.
        # Each company now makes 1 combined JSON LLM call (was 4 per company).
        # Semaphore(5) caps concurrency to avoid rate limits.
        from app.services.query_gen import generate_dynamic_queries, _normalise_requested_lenses
        try:
            enabled_lenses = _normalise_requested_lenses(req.lenses)
            peer_pool = [c.name for c in all_companies]
            _dyn_sem = asyncio.Semaphore(5)

            async def _dyn_for(c) -> tuple[str, dict]:
                peers = [n for n in peer_pool if n != c.name][:5]
                async with _dyn_sem:
                    try:
                        dyn = await generate_dynamic_queries(
                            company_name=c.name,
                            company_ticker=c.ticker,
                            intensity=req.intensity,
                            ecosystem_peers=peers,
                            lenses=enabled_lenses,
                        )
                        return c.name, dyn or {}
                    except Exception:
                        return c.name, {}

            _dyn_results = await asyncio.gather(*[_dyn_for(c) for c in all_companies])
            dynamic_queries_by_company: dict[str, dict] = {
                name: dyn for name, dyn in _dyn_results if dyn
            }
            logger.info(
                "R3 dynamic queries generated for %d/%d companies (parallel)",
                len(dynamic_queries_by_company), len(all_companies),
            )
        except Exception as exc:  # pragma: no cover - never block on LLM
            logger.warning("R3 dynamic-query generation failed: %s", exc)
            dynamic_queries_by_company = {}

        scraped: list[dict] = []
        async for result in scrape_all_companies(
            all_companies,
            req.intensity,
            requested_lenses=req.lenses,
            dynamic_queries_by_company=dynamic_queries_by_company,
        ):
            scraped.append(result)
            yield _sse("scrape_done", {
                "company_name": result["company_name"],
                "result_count": result.get("result_count", 0),
                "from_cache": result.get("from_cache", False),
                "progress": f"{len(scraped)}/{len(all_companies)}",
            })

        # ── Phase 2b (R4/R5/R6): Deep social-sentiment via Bright Data
        # Datasets. Done in parallel across companies; failures degrade
        # gracefully to SERP snippets so the scan never blocks here.
        try:
            from app.services.social_dataset import (
                extract_reddit_urls, extract_x_urls,
                collect_reddit_posts, collect_x_posts,
                aggregate_social_data, format_social_for_prompt,
            )

            async def _collect_one(sd: dict) -> None:
                results = sd.get("results") or []
                r_urls = extract_reddit_urls(results)
                x_urls = extract_x_urls(results)
                if not r_urls and not x_urls:
                    return
                reddit_posts, x_posts = await asyncio.gather(
                    collect_reddit_posts(r_urls),
                    collect_x_posts(x_urls),
                    return_exceptions=False,
                )
                social = aggregate_social_data(reddit_posts or [], x_posts or [])
                block = format_social_for_prompt(social)
                if block:
                    sd["social_block"] = block
                    sd["social_data"] = social
                    logger.info(
                        "R6 social block built for %s — reddit=%d x=%d",
                        sd.get("company_name"),
                        social["reddit"]["volume"],
                        social["x"]["volume"],
                    )

            # Only run if dataset IDs are configured (defaults set, so this
            # is always-on unless explicitly emptied in .env).
            if (
                settings.bright_data_reddit_dataset_id
                or settings.bright_data_x_dataset_id
            ):
                yield _sse("phase", {
                    "phase": "social_collect",
                    "message": "Collecting deep social sentiment...",
                })
                await asyncio.gather(*[_collect_one(sd) for sd in scraped])
        except Exception as exc:  # pragma: no cover - never block analysis
            logger.warning("R4/R5/R6 social collection failed: %s", exc)

        # ── Phase 3: Signal Extraction (per company) ──
        yield _sse("phase", {
            "phase": "analysis",
            "message": f"Analyzing {len(scraped)} companies...",
        })

        # H3: parallelize analyst LLM calls bounded to 6. Each task runs
        # extract_signals_for_company; results arrive via as_completed.
        # DB persistence + SSE yield stay serial in the main coroutine so
        # the shared session isn't contested.
        all_signals: list[dict] = []
        company_name_to_id: dict[str, int] = {}
        # L2 (v0.9): bumped 6 → 8. A 9-company ecosystem (NVIDIA + 8
        # picks) now clears in a single analyst batch instead of two.
        analysis_sem = asyncio.Semaphore(8)

        async def _analyze_one(scrape_data: dict) -> tuple[dict, dict, Exception | None]:
            async with analysis_sem:
                try:
                    sigs = await extract_signals_for_company(scrape_data)
                    return scrape_data, sigs, None
                except (Exception, asyncio.CancelledError) as e:
                    return scrape_data, {}, e

        analysis_tasks = [
            asyncio.create_task(_analyze_one(sd)) for sd in scraped
        ]
        for fut in asyncio.as_completed(analysis_tasks):
            scrape_data, signals, exc = await fut
            company_name = scrape_data["company_name"]
            company_ticker = scrape_data.get("company_ticker")
            if exc is not None:
                logger.exception("Signal extraction failed for %s", company_name)
                placeholder_signals = {
                    "company_name": company_name,
                    "lenses": [],
                    "extraction_failed": True,
                    "error": str(exc)[:500],
                }
                all_signals.append(placeholder_signals)
                # L5d: persist a CompanyScan row even on failure so the
                # scan history reflects the gap and the next run can do
                # change-detection against a real previous-state row.
                try:
                    if db_scan_id is not None:
                        co = await upsert_company_scan(
                            session,
                            scan_id=db_scan_id,
                            company_name=company_name,
                            company_ticker=company_ticker,
                            raw_results=scrape_data.get("results") or [],
                            extracted_signals=placeholder_signals,
                        )
                        if co and co.id:
                            company_name_to_id[company_name] = co.id
                        await session.commit()
                except (Exception, asyncio.CancelledError):
                    logger.exception(
                        "Persist failed-extraction company_scan failed for %s",
                        company_name,
                    )
                    await session.rollback()
                yield _sse("error", {
                    "phase": "analysis",
                    "message": f"Failed for {company_name}: {safe_error(exc)}",
                })
                continue

            all_signals.append(signals)
            await save_extracted_signals(company_name, signals)

            # H2: persist CompanyScan + materialize NewsItem rows for this company.
            try:
                if db_scan_id is not None:
                    co = await upsert_company_scan(
                        session,
                        scan_id=db_scan_id,
                        company_name=company_name,
                        company_ticker=company_ticker,
                        raw_results=scrape_data.get("results") or [],
                        extracted_signals=signals,
                    )
                    if co and co.id:
                        company_name_to_id[company_name] = co.id
                    await session.commit()
            except (Exception, asyncio.CancelledError):
                logger.exception("Persist company_scan failed for %s", company_name)
                await session.rollback()

            yield _sse("company_result", {
                **signals,
                "from_cache": scrape_data.get("from_cache", False),
            })

        # ── Phase 3.25: Cross-lens Reinforcement ──
        yield _sse("phase", {
            "phase": "reinforcement",
            "message": "Cross-referencing signals for corroboration...",
        })

        reinforcement = reinforce_signals(all_signals)
        all_signals = reinforcement["signals"]  # updated confidences
        corroborations = reinforcement["corroborations"]
        contradictions = reinforcement["contradictions"]

        yield _sse("reinforcement", {
            "corroborations": len(corroborations),
            "contradictions": len(contradictions),
            "details": {
                "corroborations": corroborations[:5],
                "contradictions": contradictions[:5],
            },
        })

        # Identify frequently mentioned companies for ecosystem expansion
        known_names = [c.name for c in all_companies]
        mentioned = extract_mentioned_companies(all_signals, known_names)

        # H10: skip the agentic follow-up loop when the user curated the
        # ecosystem on the /ecosystem picker. They explicitly told us what
        # to scan — don't second-guess by adding more companies. Keep it
        # on for the no-picker path (typing a name + Start scan).
        skip_followup = req.use_picker_only

        # ── Phase 3.5: Multi-round Agentic Follow-up ──
        for round_num in range(1, 1 if skip_followup else MAX_FOLLOWUP_ROUNDS + 1):
            yield _sse("phase", {
                "phase": "followup",
                "message": f"Follow-up round {round_num}/{MAX_FOLLOWUP_ROUNDS}...",
            })

            try:
                followup_plan = await decide_followups(
                    all_signals,
                    contradictions=contradictions,
                    mentioned_companies=mentioned if round_num == 1 else None,
                    round_num=round_num,
                )
                # H8: cap deep_dives at 3 per round so the follow-up loop
                # has a predictable upper bound. new_companies stays
                # uncapped since user flagged it as the key highlight.
                if isinstance(followup_plan.get("deep_dives"), list):
                    followup_plan["deep_dives"] = followup_plan["deep_dives"][:3]
                n_dives = len(followup_plan.get("deep_dives", []))
                n_searches = len(followup_plan.get("new_searches", []))
                n_new = len(followup_plan.get("new_companies", []))

                yield _sse("followup_plan", {
                    "round": round_num,
                    "deep_dives": n_dives,
                    "new_searches": n_searches,
                    "new_companies": n_new,
                    "reasoning": followup_plan.get("reasoning", ""),
                })

                # Nothing to do → break early
                if not (n_dives or n_searches or n_new):
                    yield _sse("followup_result", {
                        "round": round_num,
                        "message": "No follow-ups needed — signals are well-covered",
                    })
                    break

                peer_names = [c.name for c in all_companies]
                followup_results = await execute_followups(
                    followup_plan, all_signals, peer_names,
                )

                # Merge enriched signals back (with backup for rollback)
                if followup_results["enriched_signals"]:
                    for enriched in followup_results["enriched_signals"]:
                        ename = enriched.get("company_name", "").strip().lower()
                        for i, cs in enumerate(all_signals):
                            if cs.get("company_name", "").strip().lower() == ename:
                                # Backup original before override
                                enriched["_original_signals"] = cs
                                # Preserve the canonical company_name
                                enriched["company_name"] = cs["company_name"]
                                all_signals[i] = enriched

                                # Save enriched signals to cache for change detection
                                await save_extracted_signals(cs["company_name"], enriched)

                                yield _sse("company_result", {
                                    **enriched,
                                    "enriched": True,
                                    "round": round_num,
                                })
                                break

                # Handle newly discovered companies
                if followup_results["new_companies"]:
                    # L5c: dedupe case-insensitively against what we've
                    # already scanned (followup_agent can emit "Apple" and
                    # "APPLE" in the same plan, doubling scrape cost).
                    existing_names = {c.name.lower() for c in all_companies}
                    deduped: list = []
                    for new_co in followup_results["new_companies"]:
                        key = (new_co.name or "").lower()
                        if not key or key in existing_names:
                            continue
                        existing_names.add(key)
                        deduped.append(new_co)
                    followup_results["new_companies"] = deduped
                    for new_co in deduped:
                        yield _sse("phase", {
                            "phase": "followup_scrape",
                            "message": f"Scraping discovered: {new_co.name}...",
                        })
                        try:
                            sd = await scrape_company(
                                new_co, req.intensity,
                                ecosystem_peers=peer_names,
                            )
                            yield _sse("scrape_done", {
                                "company_name": sd["company_name"],
                                "result_count": sd.get("result_count", 0),
                                "from_cache": sd.get("from_cache", False),
                                "discovered": True,
                            })
                            sigs = await extract_signals_for_company(sd)
                            all_signals.append(sigs)
                            all_companies.append(new_co)
                            peer_names.append(new_co.name)

                            # Save signals to cache for change detection
                            await save_extracted_signals(new_co.name, sigs)

                            # Update ecosystem with discovered company
                            ecosystem.adjacent.append(new_co)

                            yield _sse("company_result", {
                                **sigs,
                                "discovered": True,
                            })
                        except (Exception, asyncio.CancelledError) as exc:
                            logger.warning("Follow-up company %s failed: %s", new_co.name, exc)

                    # Re-emit updated ecosystem
                    yield _sse("ecosystem", {
                        "primary_company": ecosystem.primary_company.model_dump(),
                        "competitors": [c.model_dump() for c in ecosystem.competitors],
                        "customers": [c.model_dump() for c in ecosystem.customers],
                        "suppliers": [c.model_dump() for c in ecosystem.suppliers],
                        "adjacent": [c.model_dump() for c in ecosystem.adjacent],
                        "total_companies": len(ecosystem.all_companies()),
                        "updated": True,
                    })

                yield _sse("followup_result", {
                    "round": round_num,
                    "deep_dives_completed": len(followup_results["deep_dive_results"]),
                    "searches_completed": len(followup_results["search_results"]),
                    "companies_added": len(followup_results["new_companies"]),
                    "signals_enriched": len(followup_results["enriched_signals"]),
                })

            except (Exception, asyncio.CancelledError) as exc:
                logger.exception("Follow-up round %d failed", round_num)
                yield _sse("error", {"phase": "followup", "message": safe_error(exc)})
                break

        # ── Phase 4: Synthesis ──
        yield _sse("phase", {"phase": "synthesis", "message": "Generating summary..."})
        try:
            summary = await synthesize_summary(
                all_signals,
                contradictions=contradictions,
                corroborations=corroborations,
            )
            yield _sse("summary", summary)
        except (Exception, asyncio.CancelledError) as exc:
            logger.exception("Synthesis failed")
            yield _sse("error", {"phase": "synthesis", "message": safe_error(exc)})
            summary = None

        # ── Phase 4.5: Verification ──
        if summary and "raw_output" not in summary:
            yield _sse("phase", {"phase": "verification", "message": "Fact-checking summary..."})
            try:
                verification = await verify_summary(summary, all_signals)
                yield _sse("verification", verification)

                # If verification failed and provided adjusted summary, use it
                if not verification.get("verified", True) and verification.get("adjusted_summary"):
                    summary = verification["adjusted_summary"]
                    yield _sse("summary", {**summary, "adjusted": True})
            except (Exception, asyncio.CancelledError) as exc:
                logger.exception("Verification failed")
                yield _sse("error", {"phase": "verification", "message": safe_error(exc)})

        # H2: persist synthesis (Scan.summary + Bottleneck + CompanyExposure).
        if db_scan_id is not None and summary:
            try:
                await persist_synthesis(
                    session,
                    scan_id=db_scan_id,
                    summary=summary,
                    contradictions=contradictions,
                    corroborations=corroborations,
                    company_name_to_id=company_name_to_id,
                )
                await session.commit()
            except (Exception, asyncio.CancelledError):
                logger.exception("Persist synthesis failed")
                await session.rollback()

        # ── Phase 4.75: Narrative cards per company (G4) ──
        narratives: dict[str, dict] = {}
        yield _sse("phase", {"phase": "narrative", "message": "Writing narrative cards..."})
        try:
            narratives = await generate_narratives(all_signals)
            for company_name, payload in narratives.items():
                yield _sse("narrative", {"company_name": company_name, **payload})
        except (Exception, asyncio.CancelledError) as exc:
            logger.exception("Narrative generation failed")
            yield _sse("error", {"phase": "narrative", "message": safe_error(exc)})

        # H2: persist narratives onto Scan row.
        if db_scan_id is not None and narratives:
            try:
                await persist_narratives(
                    session, scan_id=db_scan_id, narratives=narratives
                )
                await session.commit()
            except (Exception, asyncio.CancelledError):
                logger.exception("Persist narratives failed")
                await session.rollback()

        # ── Phase 4.8: Propagation in parallel — discover + peers (G4 + G6) ──
        yield _sse("phase", {"phase": "propagation", "message": "Tracing supply-chain propagation..."})
        ecosystem_payload = {
            "competitors": [c.model_dump() for c in ecosystem.competitors],
            "customers": [c.model_dump() for c in ecosystem.customers],
            "suppliers": [c.model_dump() for c in ecosystem.suppliers],
            "adjacent": [c.model_dump() for c in ecosystem.adjacent],
        }
        derived: dict | None = None
        peer_exposures: dict[str, dict] = {}
        try:
            import asyncio as _aio
            discover_task = _aio.create_task(find_derived_plays(
                primary_name=req.company_name,
                primary_ticker=req.company_ticker,
                all_company_signals=all_signals,
                ecosystem=ecosystem_payload,
                ticker_whitelist=[],  # discover mode falls back to LLM judgement
            ))
            peers_task = _aio.create_task(find_peer_exposures(
                primary_name=req.company_name,
                primary_ticker=req.company_ticker,
                all_company_signals=all_signals,
                ecosystem=ecosystem_payload,
            ))
            # L1: run both propagation calls in parallel.
            derived, peer_exposures = await asyncio.gather(
                discover_task, peers_task
            )
            yield _sse("derived_plays", derived)
            yield _sse("peer_exposures", peer_exposures)
        except (Exception, asyncio.CancelledError) as exc:
            logger.exception("Propagation failed")
            yield _sse("error", {"phase": "propagation", "message": safe_error(exc)})

        # H2: persist propagation (Scan.derived_plays + peer_exposures + DerivedExposure rows).
        if db_scan_id is not None and (derived or peer_exposures):
            try:
                await persist_propagation(
                    session,
                    scan_id=db_scan_id,
                    derived_plays=derived,
                    peer_exposures=peer_exposures,
                    company_name_to_id=company_name_to_id,
                )
                await session.commit()
            except (Exception, asyncio.CancelledError):
                logger.exception("Persist propagation failed")
                await session.rollback()

        # Shielded tail: finalize + snapshot must complete even if the client
        # disconnects mid-stream. _tail() opens its own session so it isn't
        # racing against safe_stream's finally/session.close().
        if db_scan_id is not None:
            async def _tail():
                async with SessionLocal() as _s:
                    try:
                        await finalize_scan_row(
                            _s, scan_id=db_scan_id, status="completed"
                        )
                        await _s.commit()
                    except Exception:
                        logger.exception("Finalize scan failed")
                        await _s.rollback()
                    if primary_id is not None:
                        try:
                            _snap = await build_dashboard_snapshot(
                                _s, scan_id=db_scan_id, primary_id=primary_id
                            )
                            await _s.commit()
                            return _snap
                        except Exception:
                            logger.exception("Build dashboard snapshot failed")
                            await _s.rollback()
                return None

            _tail_task = asyncio.ensure_future(_tail())
            snap = None
            try:
                snap = await asyncio.shield(_tail_task)
            except asyncio.CancelledError:
                raise  # client disconnected; _tail_task keeps running
            except Exception:
                logger.exception("Tail task raised")

            if snap is not None:
                yield _sse("snapshot_built", {
                    "snapshot_id": snap.id,
                    "scan_date": snap.scan_date.isoformat(),
                })

        # ── Done ──
        total_signals = sum(
            sum(len(l.get("signals", [])) for l in cs.get("lenses", []))
            for cs in all_signals
        )
        yield _sse("complete", {
            "scan_id": sse_scan_id,
            "db_scan_id": db_scan_id,
            "status": "completed",
            "total_signals": total_signals,
            "total_companies": len(all_signals),
            "contradictions_found": len(contradictions),
            "corroborations_found": len(corroborations),
        })
        # L5a: session close moved to safe_stream's finally so we get
        # it on both happy path and timeout / cancellation paths.

    # Decouple the pipeline from the SSE response so the scan keeps
    # running when the user closes the browser tab or navigates away.
    # The pipeline pushes SSE chunks onto this queue; the response
    # drains the queue. When the response is cancelled, ONLY the
    # response drain is cancelled — the background pipeline task
    # finishes naturally, persists results, and flips the Scan row to
    # completed.
    _EOF = object()  # sentinel for "pipeline finished"
    # Unbounded queue: events are tiny JSON strings (rarely > 4 KB
    # each). A typical scan emits ~50 events, so memory is bounded
    # in practice. Using an unbounded queue means the pipeline never
    # blocks on put() if the response drain disappears — it just
    # keeps producing events while the queue holds them until the
    # _EOF sentinel arrives.
    queue: asyncio.Queue[str | object] = asyncio.Queue()

    async def _run_pipeline_to_queue() -> None:
        """Drive stream() to completion, pushing each SSE chunk onto
        `queue`. Always pushes the _EOF sentinel last so the response
        drain (if still alive) can exit cleanly.
        """
        try:
            async with asyncio.timeout(1800):  # L5b: 30-min hard cap
                async for chunk in stream():
                    queue.put_nowait(chunk)
        except asyncio.TimeoutError:
            logger.error("scan exceeded 30 minute timeout — aborting")
            queue.put_nowait(_sse("error", {"phase": "overall", "message": "Scan exceeded 30-minute timeout"}))
            queue.put_nowait(_sse("complete", {"status": "timeout"}))
        except Exception:  # noqa: BLE001
            logger.exception("scan pipeline crashed")
            queue.put_nowait(_sse("error", {"phase": "overall", "message": "Scan pipeline crashed"}))
            queue.put_nowait(_sse("complete", {"status": "failed"}))
        finally:
            try:
                await session.close()
            except Exception:  # noqa: BLE001
                pass
            # Guaranteed terminal state. If the pipeline was torn down
            # before its tail finalised the scan (timeout / crash), the
            # row would otherwise stay 'running' forever. Flip it to
            # 'failed' in a FRESH session.
            if db_scan_id is not None:
                try:
                    from app.db.models import Scan as _Scan
                    from sqlalchemy import select as _select
                    async with SessionLocal() as _s:
                        row = (
                            await _s.execute(
                                _select(_Scan).where(_Scan.id == db_scan_id)
                            )
                        ).scalar_one_or_none()
                        if row is not None and row.status == "running":
                            await finalize_scan_row(
                                _s, scan_id=db_scan_id, status="failed"
                            )
                            await _s.commit()
                            logger.warning(
                                "scan %s torn down before completion — "
                                "finalised to failed", db_scan_id,
                            )
                except Exception:  # noqa: BLE001
                    logger.exception("guaranteed-finalize failed")
            # Always signal the response drain (if it's still alive) so
            # it can exit cleanly.
            queue.put_nowait(_EOF)

    # Fire the pipeline as a top-level task so cancellation of the
    # response handler does NOT propagate into it.
    pipeline_task = asyncio.create_task(
        _run_pipeline_to_queue(), name=f"scan-pipeline-{req.company_name}"
    )

    async def response_stream():
        """Pump events from the queue to the SSE client. Cancellation
        here only affects this drain — the pipeline_task above is
        oblivious and keeps running to completion.
        """
        try:
            while True:
                item = await queue.get()
                if item is _EOF:
                    return
                yield item
        except asyncio.CancelledError:
            # Client disconnected. The pipeline_task keeps going; queue
            # backpressure is handled by _drain_to_void inside the task.
            logger.info(
                "SSE response cancelled for scan %s — pipeline continues in background",
                db_scan_id,
            )
            raise

    return StreamingResponse(
        response_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Old /api/cache endpoints removed — superseded by /api/companies,
# /api/summary/{company}, and /api/news/{company}.


@router.delete("/scan/{scan_id}")
async def delete_scan(scan_id: int):
    """L5e: hard-delete a scan + all rows that reference it.

    Cascades:
      - Bottleneck, CompanyExposure, Recommendation, DerivedExposure,
        NewsItem, CompanyScan, SignalHistory (all keyed by scan_id)
      - DashboardSnapshot (keyed by scan_id)

    Used by operators to prune failed / partial scans without dropping
    into a Python REPL. Returns 404 when the scan_id is unknown.
    """
    from fastapi import HTTPException
    from sqlalchemy import delete, select

    from app.db.models import (
        Bottleneck,
        CompanyExposure,
        CompanyScan,
        DashboardSnapshot,
        DerivedExposure,
        NewsItem,
        Recommendation,
        Scan,
        SignalHistory,
    )

    async with SessionLocal() as session:
        scan = (
            await session.execute(select(Scan).where(Scan.id == scan_id))
        ).scalar_one_or_none()
        if scan is None:
            raise HTTPException(404, detail=f"Scan {scan_id} not found")
        # Dependency-ordered cascade — some FKs are ON DELETE CASCADE
        # already, but doing it explicitly avoids surprises with legacy
        # rows that pre-date that constraint.
        for model in (
            Bottleneck, CompanyExposure, Recommendation, DerivedExposure,
            NewsItem, CompanyScan, SignalHistory, DashboardSnapshot,
        ):
            await session.execute(delete(model).where(model.scan_id == scan_id))
        await session.execute(delete(Scan).where(Scan.id == scan_id))
        await session.commit()
        return {"status": "deleted", "scan_id": scan_id}
