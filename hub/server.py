"""Pluxa Research FastMCP server with flexible plugin discovery for hub/tools/*.py."""

from __future__ import annotations

import importlib
import pkgutil
from typing import Iterable

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

import hub.tools
from hub.config import get_settings

RESEARCH_EXTENSION_PLUGINS: tuple[str, ...] = (
    "dataset",
    "memory",
    "prompts",
    "research",
    "web",
    "writer",
)

LOADED_PLUGINS: list[str] = []


def resolve_plugin_names(
    available: Iterable[str],
    extension_mode: str = "research",
    enabled_plugins: str = "",
) -> list[str]:
    """Select which hub/tools plugins to register based on mode or explicit allowlist."""
    avail = sorted(name for name in available if not name.startswith("_"))
    explicit = [p.strip().lower() for p in enabled_plugins.split(",") if p.strip()]
    if explicit:
        allowed = set(explicit)
        return [name for name in avail if name in allowed]

    mode = (extension_mode or "research").strip().lower()
    if mode == "full":
        return avail
    allowed = set(RESEARCH_EXTENSION_PLUGINS)
    return [name for name in avail if name in allowed]


def load_plugins(mcp: FastMCP) -> list[str]:
    """Discover and register selected tool/prompt modules inside hub/tools/."""
    settings = get_settings()
    discovered = [m.name for m in pkgutil.iter_modules(hub.tools.__path__)]
    selected = resolve_plugin_names(
        discovered,
        extension_mode=settings.extension_mode,
        enabled_plugins=settings.enabled_plugins,
    )
    loaded: list[str] = []
    for name in selected:
        mod = importlib.import_module(f"hub.tools.{name}")
        register_fn = getattr(mod, "register", None)
        if callable(register_fn):
            register_fn(mcp)
            loaded.append(name)
    return loaded


def build_mcp() -> FastMCP:
    """Create and configure the stateless Streamable HTTP MCP server."""
    security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    mcp = FastMCP(
        name="pluxa-research",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/mcp",
        transport_security=security,
    )
    LOADED_PLUGINS.clear()
    LOADED_PLUGINS.extend(load_plugins(mcp))
    return mcp


mcp = build_mcp()
