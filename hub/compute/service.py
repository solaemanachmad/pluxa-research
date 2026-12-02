"""Dedicated compute MCP application, separate from legacy production routes."""
import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP

from hub.compute.mcp import register
from hub.compute.queue import Queue
from hub.compute.runtime import runtime


def create_app():
    project = os.environ["COMPUTE_PROJECT"]
    providers = os.environ["COMPUTE_PROVIDERS"].split(",")
    mcp = FastMCP("pluxa-compute", stateless_http=True, json_response=True)

    class Pool:
        current = None

        def acquire(self):
            if self.current is None:
                raise RuntimeError("Compute database unavailable")
            return self.current.acquire()

    pool = Pool()
    register(mcp, Queue(pool), project)
    subapp = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app):
        pool.current = await asyncpg.create_pool(os.environ["COMPUTE_DATABASE_URL"])
        try:
            async with runtime(pool.current, providers):
                async with mcp.session_manager.run():
                    yield
        finally:
            await pool.current.close()
            pool.current = None

    app = FastAPI(lifespan=lifespan)
    # Local-only staging entrypoint; deploy behind authenticated gateway.
    app.mount("/", subapp)
    return app
