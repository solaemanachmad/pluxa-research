"""Web Reader & Context7 Live Documentation MCP tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.services import web as web_svc


def register(mcp: FastMCP) -> None:
    """Attach Context7 live documentation and web fetching tools to FastMCP."""

    @mcp.tool()
    async def docs(library: str, topic: str = "", max_chars: int = 6000) -> dict[str, Any]:
        """Fetch live, up-to-date documentation for a library/framework via Context7 (with PyPI fallback)."""
        return await web_svc.search_docs(library=library, topic=topic, max_chars=max_chars)

    @mcp.tool()
    async def fetch(url: str, max_chars: int = 8000) -> dict[str, Any]:
        """Fetch a public web URL or documentation page and convert HTML into clean plain text."""
        return await web_svc.fetch_page(url=url, max_chars=max_chars)
