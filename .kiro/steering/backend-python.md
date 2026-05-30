---
inclusion: fileMatch
fileMatchPattern: 'backend/**/*.py'
---

# Backend Python conventions

## Language baseline

- Python **3.12** (`requires-python = ">=3.12, <3.14"` in `pyproject.toml`).
- All new code must use **type hints**.
- Prefer `from __future__ import annotations` at the top of new modules
  so forward refs work without quoting.
- Use `pathlib.Path` over `os.path`.
- Use `datetime.now(timezone.utc)` — never naive datetimes. The DB
  expects timezone-aware values.

## FastAPI patterns

- Routers live in `app/api/<name>.py` with a module-level
  `router = APIRouter(prefix="/api", tags=[...])`.
- Mount routers in `main.py`.
- Endpoints are `async def`. Don't write sync handlers — the whole
  stack is async (`asyncpg`, SQLAlchemy 2.0 async).
- Use Pydantic v2 models from `app.models.schemas` for request /
  response bodies.
- Read settings via the `settings` singleton from `app.core.config`.
  Never read `os.environ` directly inside route code.
- Long-running operations (scans, snapshot rebuilds) stream via SSE.
  The pure-ASGI `RequestIdMiddleware` in `main.py` preserves SSE
  streaming — do not wrap with `BaseHTTPMiddleware` (it buffers).

## SQLAlchemy / async session

- Sessions come from `Depends(get_session)` — do not construct them by
  hand inside route code.
- Wrap multi-statement writes with `await session.commit()` at the end.
  Roll back on exception.
- Use `asyncio.shield()` around persistence calls that must survive
  client disconnect.
- New tables: define a `SQLModel` with `table=True` in `app/db/models.py`,
  then create an Alembic migration via
  `uv run alembic revision --autogenerate -m "..."` and **review the
  generated SQL** before applying.

## Google ADK agents

- Agents live in `app/agents/agent.py`. Each agent gets a name, a
  carefully-versioned prompt, and `tools=[]`.
- Model wiring: `MODEL = LiteLlm(...)` is built in module scope from
  `settings.azure_*` config. Don't override per-agent.
- When adding a new agent, also update `spec/SPEC.yaml`'s agent section and
  the pipeline call site (`app/services/pipeline.py` or
  `app/api/scan.py`).
- LLM output must be parsed via `_parse_json()` — never `json.loads()`
  directly, because models occasionally wrap output in markdown fences.

## Bright Data

- Article fetching goes through `bright_data.browser_fetch()`. With
  `BRIGHT_DATA_UNLOCKER_ZONE` set (production default), this routes
  through the REST `article_fetch()` path — pure async, no Playwright.
- Playwright is in `pyproject.toml` for *legacy fallback only*. Do not
  add new code that depends on running a local browser; the Container
  App image has no Chromium installed.
- SERP and article concurrency are bounded by separate semaphores
  (`bright_data_serp_concurrency`, `bright_data_article_concurrency`).
  Do not bypass them.

## Error handling

- Catch `asyncio.CancelledError` separately and re-raise after cleanup —
  it signals client disconnect, not a real error.
- Use `app.services.observability.signal_dropped()` for structured
  drop-reason logging when a signal can't be persisted.
- Never `except Exception: pass` — at minimum log via the module's
  logger.

## Cron worker

- The in-process cron loop is `app/services/cron_worker.py`. It ticks
  every `CRON_TICK_SECONDS` and fires due `ScheduleConfig` rows.
- **Never raise `max_replicas` above 1** without externalising cron
  first — multi-replica would fire each schedule N times.
- `next_run_at` is advanced **before** firing so a crash mid-scan
  doesn't loop. Preserve this contract in any cron-related change.

## Tests

- Pytest with `pytest-asyncio`. Mark async tests `@pytest.mark.asyncio`.
- Integration tests hit the real Neon DB; don't mock the database.
  The project was burned by mock/real divergence — see `spec/GUARDRAIL.md`.

## Common gotchas

- DATABASE_URL uses `sslmode=require` from Neon. The
  `Settings.database_url_async` property rewrites this to `ssl=require`
  for asyncpg compatibility, and strips `channel_binding=...`. Don't
  hand-edit the URL before passing to SQLAlchemy.
- `PYTHONIOENCODING=utf-8` is set in the Container image. Locally on
  Windows, console output may mangle non-ASCII characters; this is a
  shell-encoding issue, not a code bug.
- Module-level `logger = logging.getLogger(__name__)` is bridged to
  uvicorn's handlers in `main.py`. Other root-logger setups will silently
  swallow output.
