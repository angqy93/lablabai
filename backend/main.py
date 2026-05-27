"""ConstraintAlpha API — FastAPI entry point."""

import os
from app.core.config import settings

os.environ.setdefault("AZURE_API_KEY", settings.azure_api_key)
os.environ.setdefault("AZURE_API_BASE", settings.azure_api_base)
os.environ.setdefault("AZURE_API_VERSION", settings.azure_api_version)

from google.adk.features import FeatureName, override_feature_enabled

override_feature_enabled(FeatureName.JSON_SCHEMA_FOR_FUNC_DECL, False)

from fastapi import FastAPI

from app.api.scan import router as scan_router

app = FastAPI(
    title="ConstraintAlpha",
    description="Enterprise Supply Chain Intelligence — Agentic Workflow",
    version="0.1.0",
)

app.include_router(scan_router)


@app.get("/health")
async def health():
    return {"status": "ok"}

