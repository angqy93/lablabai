from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    bright_data_api_key: str = ""
    bright_data_serp_zone: str = "serp_api1"
    bright_data_browser_wss: str = ""
    azure_api_key: str = ""
    azure_api_base: str = ""
    azure_api_version: str = "2024-12-01-preview"
    azure_deployment_name: str = "DeepSeek-R1"
    database_url: str = ""
    cors_origins: str = "http://localhost:3000"
    admin_token: str = "dev-admin-token"  # override in .env for non-dev

    model_config = {"env_file": ".env", "extra": "ignore"}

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
