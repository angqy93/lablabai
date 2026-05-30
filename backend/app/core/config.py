from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    bright_data_api_key: str = ""
    bright_data_serp_zone: str = "serp_api1"
    bright_data_browser_wss: str = ""
    azure_api_key: str = ""
    azure_api_base: str = ""
    azure_api_version: str = "2024-12-01-preview"
    azure_deployment_name: str = "DeepSeek-R1"

    # AI/ML API — primary LLM provider for the 7-agent pipeline. Each
    # agent gets routed to a model best fit for its job (knowledge recall,
    # high-volume extraction, cross-source synthesis, prose writing, etc).
    # All requests share one OpenAI-compatible endpoint + API key.
    # When aiml_api_key is empty the code falls back to Azure (the
    # historical path), so flipping providers is a single env-var change.
    aiml_api_key: str = ""
    aiml_api_base: str = "https://api.aimlapi.com/v1"
    # Baseline model used when a per-agent override is not set.
    aiml_model_default: str = "gpt-4o-mini"
    # Per-agent model overrides. Empty string falls through to default.
    # Capability-justified mix (2026-05-30). Each pick has a single
    # justification — see PR description / spec/SPEC.yaml for rationale.
    #
    #   ecosystem      sonnet     — corporate taxonomy accuracy on rare call
    #   analyst        gemini-2.5 — JSON reliability + signal nuance, 5x/scan
    #   followup       haiku      — Claude judgment at cheap tier
    #   coordinator    sonnet     — top-tier cross-source synthesis (the brain)
    #   verification   ds-reasoner — cross-model adversarial CoT review
    #   propagation    gpt-4o     — multi-hop reasoning + corporate knowledge
    #   narrative      haiku      — Claude voice for research notes, cheap tier
    #
    # 4 providers active per scan (Anthropic, Google, DeepSeek, OpenAI).
    aiml_model_ecosystem: str = "claude-sonnet-4-5"
    aiml_model_analyst: str = "gemini-2.5-flash"
    aiml_model_followup: str = "claude-haiku-4-5"
    aiml_model_coordinator: str = "claude-sonnet-4-5"
    aiml_model_verification: str = "deepseek-reasoner"
    aiml_model_propagation: str = "gpt-4o"
    aiml_model_narrative: str = "claude-haiku-4-5"
    database_url: str = ""
    cors_origins: str = "http://localhost:3000"
    admin_token: str = "dev-admin-token"  # override in .env for non-dev
    # K3: in-process cron worker. CRON_ENABLED=False disables it (handy
    # for local dev). CRON_TICK_SECONDS controls the poll cadence —
    # override to 5 for the demo so judges see the worker fire quickly.
    cron_enabled: bool = True
    cron_tick_seconds: int = 60
    # Watchdog: any scan stuck in 'running' longer than this (minutes) is
    # an orphan — its driving request died before finalising it. The sweep
    # flips it to 'failed' so the UI/scan_calendar stop showing a ghost
    # scan. Must stay ABOVE the 30-min in-request hard cap (scan.py
    # asyncio.timeout(1800)) so it never kills a legitimately-running scan.
    scan_watchdog_minutes: int = 35
    # M3: per-IP throttle on POST /api/scan. 0 disables; default is loose
    # enough for hackathon judges to play but tight enough to stop a
    # runaway client from burning the Azure DeepSeek quota.
    rate_limit_scans_per_minute: int = 3
    # Demo: hard cap on watchlist size to protect API quota and remove
    # the temptation for visitors to spin up arbitrary primaries.
    # Adding a company beyond this number returns 409. Editing an
    # already-tracked company's schedule is unaffected.
    max_watchlist_size: int = 6
    # Demo: removals from the watchlist are disabled to keep the demo
    # picker stable. Set False to re-enable POST /watchlist/{co}/remove.
    allow_watchlist_remove: bool = False
    # M5: split SERP / article semaphores in bright_data. False reverts
    # to the single-semaphore path. Caps tuned for the demo Bright Data
    # zone — bump if you upgrade the plan.
    bright_data_split_sems: bool = True
    bright_data_serp_concurrency: int = 8
    bright_data_article_concurrency: int = 4
    # M6: pre-warmed Playwright CDP pool. 0 disables (one-shot CDP per
    # fetch — the v0.9 behaviour).
    browser_pool_size: int = 2
    # Phase 22.2: Bright Data Web Unlocker zone. When set, browser_fetch
    # routes article scraping through the REST API (same endpoint as
    # SERP) instead of Playwright CDP. This bypasses the Windows
    # thread-affinity bug that made the CDP path return empty content.
    # Empty string falls back to the legacy CDP path.
    bright_data_unlocker_zone: str = ""

    # R4 / R5 (v0.10.2): Bright Data Dataset v3 IDs for deep social
    # sentiment. Empty string disables — analyst falls back to SERP
    # snippets gracefully. Defaults match the verified working IDs.
    bright_data_reddit_dataset_id: str = "gd_lvz8ah06191smkebj4"
    bright_data_x_dataset_id: str = "gd_lwxkxvnf1cynvib9co"

    model_config = {"env_file": ".env", "extra": "ignore"}

    # L6: required env vars fail at startup with a clear message instead
    # of producing a confusing httpx / asyncpg error on the first request.
    # admin_token keeps its dev default on purpose — demo runs without auth.
    @field_validator(
        "bright_data_api_key",
        "azure_api_key",
        "database_url",
        mode="before",
    )
    @classmethod
    def _require_non_empty(cls, v, info):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError(
                f"{info.field_name.upper()} env var is required — set it in backend/.env"
            )
        return v

    @property
    def database_url_async(self) -> str:
        """Return the DATABASE_URL normalized for asyncpg + SQLAlchemy.

        Accepts the raw Neon-style 'postgresql://...?sslmode=require' URL
        and rewrites the driver + ssl param so SQLAlchemy + asyncpg accept it.
        """
        url = self.database_url
        if not url:
            return url
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        # asyncpg uses `ssl=...` not `sslmode=...`
        url = url.replace("sslmode=require", "ssl=require")
        url = url.replace("sslmode=prefer", "ssl=prefer")
        url = url.replace("sslmode=disable", "ssl=disable")
        # Neon's pooled URLs sometimes include channel_binding; asyncpg rejects it.
        # Strip it; asyncpg negotiates SSL fine without that param.
        if "channel_binding=" in url:
            parts = url.split("?", 1)
            if len(parts) == 2:
                base, qs = parts
                kept = [p for p in qs.split("&") if not p.startswith("channel_binding=")]
                url = base + ("?" + "&".join(kept) if kept else "")
        return url

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
