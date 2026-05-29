"""ConstraintAlpha API — FastAPI entry point."""

import logging
import os
import uuid
from contextlib import asynccontextmanager

from app.core.config import settings

os.environ.setdefault("AZURE_API_KEY", settings.azure_api_key)
os.environ.setdefault("AZURE_API_BASE", settings.azure_api_base)
os.environ.setdefault("AZURE_API_VERSION", settings.azure_api_version)

from google.adk.features import FeatureName, override_feature_enabled

override_feature_enabled(FeatureName.JSON_SCHEMA_FOR_FUNC_DECL, False)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.brief import router as brief_router
from app.api.calibration import router as calibration_router
from app.api.catalysts import router as catalysts_router
from app.api.companies import router as companies_router
from app.api.dashboard import router as dashboard_router
from app.api.derived import router as derived_router
from app.api.diff import router as diff_router
from app.api.directory import router as directory_router
from app.api.ecosystem import router as ecosystem_router
from app.api.evidence import router as evidence_router
from app.api.watchlist import router as watchlist_router
from app.api.quotes import router as quotes_router
from app.api.peer import router as peer_router
from app.api.readacross import router as readacross_router
from app.api.recommendation import router as recommendation_router
from app.api.scan import router as scan_router
from app.api.scans import router as scans_router
from app.db.engine import engine
from app.services.browser_pool import close_pool, init_pool
from app.services.cron_worker import start_cron_worker, stop_cron_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    # K3: in-process cron worker. No-op when CRON_ENABLED=false.
    start_cron_worker()
    # M6: pre-warm CDP browser pool. No-op when BROWSER_POOL_SIZE=0.
    try:
        await init_pool()
    except Exception:
        # Pool warm-up must never block app boot — fall back to one-shot
        # CDP path inside bright_data.browser_fetch.
        logging.getLogger(__name__).exception(
            "M6 browser pool warm-up failed — proceeding without pool"
        )
    try:
        yield
    finally:
        await close_pool()
        await stop_cron_worker()
        await engine.dispose()


app = FastAPI(
    title="ConstraintAlpha",
    description="Enterprise Supply Chain Intelligence — Agentic Workflow",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_req_logger = logging.getLogger("constraintalpha.request")
# M1: bridge our module loggers to uvicorn's handler so [req-XXXXXXXX],
# BrowserPool, signal_drop and other module logger.info() calls actually
# print. Without this they bubble up to the root logger which uvicorn
# silently disables, and the lines vanish.
_uv_logger = logging.getLogger("uvicorn")
if _uv_logger.handlers:
    _root = logging.getLogger()
    for _h in _uv_logger.handlers:
        if _h not in _root.handlers:
            _root.addHandler(_h)
    _root.setLevel(logging.INFO)


class RequestIdMiddleware:
    """M1: pure-ASGI middleware so SSE responses still stream.

    Starlette's BaseHTTPMiddleware buffers streaming responses into
    memory, which broke /api/scan's SSE under the @app.middleware
    decorator. Implementing the ASGI protocol directly keeps the
    streaming contract intact while still stamping headers + logs.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex[:8]
        scope.setdefault("state", {})["request_id"] = rid
        method = scope.get("method", "?")
        path = scope.get("path", "?")
        _req_logger.info("[req-%s] %s %s", rid, method, path)

        rid_bytes = rid.encode("ascii")

        async def _send(event):
            if event["type"] == "http.response.start":
                headers = list(event.get("headers") or [])
                headers.append((b"x-request-id", rid_bytes))
                event = {**event, "headers": headers}
                _req_logger.info(
                    "[req-%s] -> %s", rid, event.get("status", "?"),
                )
            await send(event)

        await self.app(scope, receive, _send)


app.add_middleware(RequestIdMiddleware)

app.include_router(scan_router)
app.include_router(companies_router)
app.include_router(ecosystem_router)
app.include_router(dashboard_router)
app.include_router(peer_router)
app.include_router(readacross_router)
app.include_router(brief_router)
app.include_router(recommendation_router)
app.include_router(quotes_router)
app.include_router(scans_router)
app.include_router(diff_router)
app.include_router(admin_router)
app.include_router(directory_router)
app.include_router(calibration_router)
app.include_router(catalysts_router)
app.include_router(derived_router)
app.include_router(evidence_router)
app.include_router(watchlist_router)


@app.get("/health")
async def health():
    """L7: verify the database is reachable before reporting healthy.

    Returns 200 in both healthy and degraded modes so deploy probes don't
    cycle the pod on a transient DB hiccup. The "status" key flips to
    "degraded" when the DB ping fails; "checks" carries the per-dependency
    result for observability.
    """
    from sqlalchemy import text

    from app.db.engine import SessionLocal

    checks: dict[str, str] = {}
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {str(exc)[:200]}"
    status_label = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status_label, "checks": checks}
