"""Academic Writer MCP tool: literature matrix, experiment tables, and LaTeX manuscripts."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.services import writer as writer_svc


def register(mcp: FastMCP) -> None:
    """Attach the unified academic writer tool to FastMCP."""

    @mcp.tool()
    async def write(
        kind: str = "matrix",
        project: str = "general",
        fmt: str = "markdown",
        template: str = "ieee",
        title: str = "",
        authors: str = "Author Name",
        metrics: list[str] | None = None,
        caption: str = "Experimental Results Comparison",
        tex_source: str = "",
    ) -> dict[str, Any]:
        """Generate or validate academic outputs. kind: 'matrix' (literature review) | 'table' (experiment comparison) | 'manuscript' (IEEE/Springer/Elsevier LaTeX) | 'check' (validate LaTeX)."""
        target = (kind or "matrix").strip().lower()
        if target == "matrix":
            return await writer_svc.build_paper_matrix(project=project, fmt=fmt)
        if target == "table":
            return await writer_svc.build_exp_table(
                project=project,
                metrics=metrics,
                fmt=fmt if fmt in ("latex", "markdown") else "latex",
                caption=caption,
            )
        if target == "manuscript":
            return await writer_svc.build_latex_manuscript(
                project=project,
                template=template,
                title=title,
                authors=authors,
            )
        if target == "check":
            if not tex_source.strip():
                return {"error": "Provide 'tex_source' when kind='check'."}
            return writer_svc.check_latex(tex_source)
        return {"error": f"Unsupported kind '{kind}'. Use matrix, table, manuscript, or check."}
