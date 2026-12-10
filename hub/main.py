"""Combined ASGI application serving MCP (/mcp), Orchestrator API (/api), and /health."""

from __future__ import annotations

from contextlib import asynccontextmanager

from typing import Any

from fastapi import FastAPI

from hub.api import router as api_router
from hub.auth import TokenMiddleware
from hub.config import get_settings
from hub.db import db
from hub.research_api import router as research_router
from hub.server import LOADED_PLUGINS, mcp
from hub.ui import router as ui_router

# Initialize streamable HTTP sub-app before lifespan starts
mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await db.connect()
    async with mcp.session_manager.run():
        yield
    await db.close()


def create_app() -> FastAPI:
    application = FastAPI(
        title="Pluxa Research",
        version="0.5.0",
        lifespan=lifespan,
    )
    application.add_middleware(TokenMiddleware)

    @application.get("/health")
    async def health() -> dict[str, Any]:
        settings = get_settings()
        return {
            "status": "ok",
            "service": "pluxa-research",
            "version": "0.5.0",
            "mode": settings.extension_mode,
            "plugins": list(LOADED_PLUGINS),
        }

    application.include_router(research_router)
    application.include_router(api_router)
    application.include_router(ui_router)
    application.mount("/", mcp_app)
    return application


app = create_app()
