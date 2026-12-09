"""Shared cross-AI memory & multi-project categorization tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db
from hub.services import memory as mem_svc


def register(mcp: FastMCP) -> None:
    """Attach shared memory and project categorization tools to FastMCP."""

    @mcp.tool()
    async def notes(
        action: str = "context",
        project: str = "general",
        title: str = "",
        content: str = "",
        author_ai: str = "unknown",
        name: str = "",
        category: str = "",
        status: str = "",
        description: str = "",
        tags: list[str] | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        """Manage shared project memory and workspaces. action: 'context' | 'save' | 'projects' | 'project' (create/update)."""
        act = (action or "context").strip().lower()
        if act == "context":
            return await mem_svc.get_context(project=project, limit=limit)
        if act == "save":
            if not title.strip() or not content.strip():
                return {"error": "Provide 'title' and 'content' to save a note."}
            return await db.save_note(
                project_slug=project,
                title=title,
                content=content,
                author_ai=author_ai,
                tags=tags or [],
            )
        if act == "projects":
            items = await db.list_projects(category=category, status=status)
            return {"count": len(items), "projects": items}
        if act == "project":
            return await db.ensure_project(
                slug=project,
                name=name or project,
                category=category or "research",
                status=status or "active",
                description=description,
                tags=tags or [],
            )
        return {"error": f"Unsupported action '{action}'. Use context, save, projects, or project."}
