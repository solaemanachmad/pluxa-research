"""Reusable MCP Prompts and full project JSON backup tool."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db


def register(mcp: FastMCP) -> None:
    """Register reusable MCP prompts and project backup/export tools."""

    @mcp.prompt()
    def lit_review(project: str = "eye_movement", topic: str = "CNN and Multi-Head Attention") -> str:
        """Standard workflow prompt for conducting a token-efficient literature review."""
        return (
            f"We are working on project '{project}' focusing on '{topic}'.\n"
            f"1. Call `notes(action='context', project='{project}')` to check existing papers and notes.\n"
            f"2. Call `kb(project='{project}', query='{topic}')` and `find(query='{topic}')`.\n"
            f"3. Ingest promising papers via `ingest(project='{project}', source=...)`, save code links via `refs(action='save', ...)`, and generate `write(kind='matrix', project='{project}')`.\n"
            f"4. Conclude by saving key findings with `notes(action='save', project='{project}', ...)`."
        )

    @mcp.prompt()
    def ai_handoff(project: str = "general", current_ai: str = "claude") -> str:
        """Prompt to save a structured session checkpoint before switching to another AI client."""
        return (
            f"Before ending this session on {current_ai}, call `notes(action='save', project='{project}', author_ai='{current_ai}', ...)` summarizing:\n"
            f"- What we completed in this session\n"
            f"- Key decisions, papers, or code references saved\n"
            f"- Exact next steps for the next AI client to continue."
        )

    @mcp.tool()
    async def backup(project: str) -> dict[str, Any]:
        """Export a complete portable JSON snapshot of a project (notes, papers, code references, datasets)."""
        proj = await db.ensure_project(project)
        slug = proj["slug"]
        notes = await db.list_notes(slug, limit=200)
        papers = await db.list_papers(slug, limit=200)
        code_refs = await db.list_code_refs(project_slug=slug, limit=200)
        datasets = await db.list_datasets(project_slug=slug)
        return {
            "project": proj,
            "counts": {
                "notes": len(notes),
                "papers": len(papers),
                "code_references": len(code_refs),
                "datasets": len(datasets),
            },
            "notes": notes,
            "papers": papers,
            "code_references": code_refs,
            "datasets": datasets,
        }
