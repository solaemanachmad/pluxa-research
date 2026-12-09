"""Dataset Registry MCP tools with first-class Kaggle dataset linking."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db


def register(mcp: FastMCP) -> None:
    """Attach Dataset Registry tools to the unified FastMCP server."""

    @mcp.tool()
    async def datasets(
        action: str = "list",
        slug: str = "",
        project: str = "",
        name: str = "",
        location: str = "",
        kaggle_ref: str = "",
        mount_path: str = "",
        fmt: str = "csv",
        num_samples: int = 0,
        num_classes: int = 0,
        size_mb: float = 0.0,
        description: str = "",
    ) -> dict[str, Any]:
        """Manage the dataset catalog. action: 'list' | 'get' | 'save'."""
        act = (action or "list").strip().lower()
        if act == "list":
            items = await db.list_datasets(project_slug=project, location=location)
            return {"count": len(items), "datasets": items}
        if act == "get":
            if not slug.strip():
                return {"error": "Provide 'slug' to get a dataset."}
            ds = await db.get_dataset(slug)
            return ds or {"error": f"Dataset '{slug}' not found."}
        if act == "save":
            if not slug.strip() or not name.strip():
                return {"error": "Provide 'slug' and 'name' to register a dataset."}
            return await db.upsert_dataset(
                slug=slug,
                project_slug=project or "general",
                name=name,
                location=location or "kaggle",
                kaggle_ref=kaggle_ref,
                mount_path=mount_path,
                fmt=fmt,
                num_samples=num_samples,
                num_classes=num_classes,
                size_mb=size_mb,
                description=description,
            )
        return {"error": f"Unsupported action '{action}'. Use list, get, or save."}
