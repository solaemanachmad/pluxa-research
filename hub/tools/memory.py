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
        note_id: int | None = None,
        query: str = "",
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
        """Manage shared project memory and workspaces. action: 'context' | 'list' | 'save' | 'update' | 'delete' | 'projects' | 'project'."""
        act = (action or "context").strip().lower()
        if act == "context":
            return await mem_svc.get_context(project=project, limit=limit)
        if act == "list":
            items = await db.list_notes(project_slug=project, limit=limit, query_text=query)
            return {"project": project, "count": len(items), "notes": items}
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
        if act == "update":
            if note_id is None:
                return {"error": "Provide 'note_id' to update a note."}
            updated = await db.update_note(
                note_id=note_id,
                title=title if title != "" else None,
                content=content if content != "" else None,
                tags=tags,
            )
            return updated or {"error": f"Note {note_id} not found."}
        if act == "delete":
            if note_id is None:
                return {"error": "Provide 'note_id' to delete a note."}
            ok = await db.delete_note(note_id)
            return {"deleted": ok, "note_id": note_id}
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
        return {"error": f"Unsupported action '{action}'. Use context, list, save, update, delete, projects, or project."}
