"""Academic Writer, Persistent LaTeX Drafts, and Peer-Review Revision MCP tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db
from hub.services import latex as latex_svc
from hub.services import writer as writer_svc


def register(mcp: FastMCP) -> None:
    """Attach write, draft, and reviews tools to FastMCP."""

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
        exp_name: str = "",
        dataset_slug: str = "",
        target_node: str = "kaggle",
        exp_metrics: dict[str, Any] | None = None,
        artifact_url: str = "",
    ) -> dict[str, Any]:
        """Generate academic outputs or log benchmark metrics. kind: 'matrix' | 'table' | 'manuscript' | 'check' | 'experiment'."""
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
            ms_proj = "general" if project in ("", "all") else project
            return await writer_svc.build_latex_manuscript(
                project=ms_proj,
                template=template,
                title=title,
                authors=authors,
            )
        if target == "check":
            if not tex_source.strip():
                return {"error": "Provide 'tex_source' when kind='check'."}
            return writer_svc.check_latex(tex_source)
        if target == "experiment":
            if not exp_name.strip():
                return {"error": "Provide 'exp_name' when kind='experiment'."}
            target_proj = "general" if project in ("", "all") else project
            return await db.record_experiment(
                project_slug=target_proj,
                name=exp_name,
                target_node=target_node,
                dataset_slug=dataset_slug,
                metrics=exp_metrics or {},
                artifact_url=artifact_url,
                created_by="mcp",
            )
        return {"error": f"Unsupported kind '{kind}'. Use matrix, table, manuscript, check, or experiment."}

    @mcp.tool()
    async def draft(
        action: str = "list",
        project: str = "all",
        manuscript_id: int | None = None,
        title: str = "",
        venue: str = "",
        template: str = "ieee",
        status: str = "",
        round_name: str = "",
        deadline: str = "",
        authors: str = "",
        repo_ref: str = "",
        tex_source: str = "",
    ) -> dict[str, Any]:
        """Manage persistent LaTeX manuscripts. action: 'list' | 'get' | 'save' | 'compile' | 'delete'."""
        act = (action or "list").strip().lower()
        if act == "list":
            items = await db.list_manuscripts(project_slug=project)
            return {"count": len(items), "manuscripts": items}
        if act == "get":
            if manuscript_id is None:
                return {"error": "Provide 'manuscript_id' to get a manuscript."}
            item = await db.get_manuscript(manuscript_id)
            return item or {"error": f"Manuscript {manuscript_id} not found."}
        if act == "save":
            if manuscript_id is not None:
                updated = await db.update_manuscript(
                    manuscript_id,
                    title=title or None,
                    venue=venue if venue != "" else None,
                    template=template if template != "" else None,
                    status=status or None,
                    round_name=round_name or None,
                    deadline=deadline if deadline != "" else None,
                    authors=authors if authors != "" else None,
                    repo_ref=repo_ref if repo_ref != "" else None,
                    tex_source=tex_source if tex_source != "" else None,
                )
                return updated or {"error": f"Manuscript {manuscript_id} not found."}
            if not title.strip():
                return {"error": "Provide 'title' to create a new manuscript."}
            target_proj = "general" if project in ("", "all") else project
            tex = tex_source
            if not tex.strip():
                scaffold = await writer_svc.build_latex_manuscript(
                    project=target_proj,
                    template=template or "ieee",
                    title=title,
                    authors=authors or "Author Name",
                )
                tex = scaffold.get("tex", "")
            return await db.create_manuscript(
                project_slug=target_proj,
                title=title,
                venue=venue,
                template=template or "ieee",
                status=status or "drafting",
                round_name=round_name or "R0",
                deadline=deadline,
                authors=authors or "Author Name",
                repo_ref=repo_ref,
                tex_source=tex,
            )
        if act == "compile":
            if manuscript_id is None:
                return {"error": "Provide 'manuscript_id' to compile."}
            ms = await db.get_manuscript(manuscript_id)
            if not ms:
                return {"error": f"Manuscript {manuscript_id} not found."}
            bib = ms.get("bibtex_source") or (await writer_svc.export_bibtex(ms["project_slug"])).get("bibtex", "")
            res = await latex_svc.compile_latex(tex_source or ms.get("tex_source", ""), bibtex_source=bib)
            return {
                "ok": res.get("ok", False),
                "manuscript_id": manuscript_id,
                "size_bytes": res.get("size_bytes", 0),
                "engine": res.get("engine", ""),
                "errors": res.get("errors", []),
            }
        if act == "delete":
            if manuscript_id is None:
                return {"error": "Provide 'manuscript_id' to delete."}
            ok = await db.delete_manuscript(manuscript_id)
            return {"deleted": ok, "manuscript_id": manuscript_id}
        return {"error": f"Unsupported action '{action}'. Use list, get, save, compile, or delete."}

    @mcp.tool()
    async def reviews(
        action: str = "list",
        manuscript_id: int | None = None,
        comment_id: int | None = None,
        reviewer: str = "Reviewer 1",
        round_name: str = "R1",
        category: str = "other",
        severity: str = "major",
        status: str = "",
        comment: str = "",
        response: str = "",
        changes_made: str = "",
        evidence_ref: str = "",
        raw_email: str = "",
        fmt: str = "markdown",
    ) -> dict[str, Any]:
        """Manage peer-review comments and rebuttal export. action: 'list' | 'add' | 'update' | 'import' | 'rebuttal' | 'delete'."""
        act = (action or "list").strip().lower()
        if act == "list":
            if manuscript_id is None:
                return {"error": "Provide 'manuscript_id' to list reviews."}
            items = await db.list_review_comments(manuscript_id, status=status)
            return {"count": len(items), "reviews": items}
        if act == "add":
            if manuscript_id is None or not comment.strip():
                return {"error": "Provide 'manuscript_id' and 'comment'."}
            ms = await db.get_manuscript(manuscript_id)
            if not ms:
                return {"error": f"Manuscript {manuscript_id} not found."}
            return await db.create_review_comment(
                manuscript_id=manuscript_id,
                project_slug=ms["project_slug"],
                comment=comment,
                round_name=round_name,
                reviewer=reviewer,
                category=category,
                severity=severity,
                status=status or "open",
                response=response,
                changes_made=changes_made,
                evidence_ref=evidence_ref,
            )
        if act == "update":
            if comment_id is None:
                return {"error": "Provide 'comment_id' to update."}
            updated = await db.update_review_comment(
                comment_id,
                status=status or None,
                response=response if response != "" else None,
                changes_made=changes_made if changes_made != "" else None,
                evidence_ref=evidence_ref if evidence_ref != "" else None,
            )
            return updated or {"error": f"Review comment {comment_id} not found."}
        if act == "import":
            if manuscript_id is None or not raw_email.strip():
                return {"error": "Provide 'manuscript_id' and 'raw_email'."}
            ms = await db.get_manuscript(manuscript_id)
            if not ms:
                return {"error": f"Manuscript {manuscript_id} not found."}
            parsed = latex_svc.parse_reviewer_email(raw_email, default_round=round_name)
            created = []
            for entry in parsed["comments"]:
                row = await db.create_review_comment(
                    manuscript_id=manuscript_id,
                    project_slug=ms["project_slug"],
                    comment=entry["comment"],
                    round_name=entry["round"],
                    reviewer=entry["reviewer"],
                    category=entry["category"],
                    severity=entry["severity"],
                )
                created.append(row)
            return {"imported": len(created), "deadline": parsed["deadline"], "reviews": created}
        if act == "rebuttal":
            if manuscript_id is None:
                return {"error": "Provide 'manuscript_id' to export rebuttal."}
            ms = await db.get_manuscript(manuscript_id)
            if not ms:
                return {"error": f"Manuscript {manuscript_id} not found."}
            items = await db.list_review_comments(manuscript_id)
            return latex_svc.build_rebuttal(ms, items, fmt=fmt)
        if act == "delete":
            if comment_id is None:
                return {"error": "Provide 'comment_id' to delete."}
            ok = await db.delete_review_comment(comment_id)
            return {"deleted": ok, "comment_id": comment_id}
        return {"error": f"Unsupported action '{action}'. Use list, add, update, import, rebuttal, or delete."}
