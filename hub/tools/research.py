"""Research MCP tools: find, ingest, papers, kb, refs, and cite."""

from __future__ import annotations

import re
from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db
from hub.services import papers as paper_svc
from hub.services import rag as rag_svc
from hub.services import writer as writer_svc

_ARXIV_HINT = re.compile(r"^(?:arxiv:|https?://(?:www\.)?arxiv\.org/|\d{4}\.\d{4,5}(?:v\d+)?$)", re.IGNORECASE)


def register(mcp: FastMCP) -> None:
    """Attach concise, single-word research tools to FastMCP."""

    @mcp.tool()
    async def find(
        query: str = "",
        doi: str = "",
        limit: int = 5,
        source: str = "all",
    ) -> dict[str, Any]:
        """Search academic papers across OpenAlex, Semantic Scholar, and arXiv, or verify a DOI via CrossRef."""
        if doi.strip():
            return await paper_svc.lookup_doi(doi)
        if not query.strip():
            return {"error": "Provide 'query' or 'doi'."}
        return await paper_svc.search_papers(query=query, limit=limit, source=source)

    @mcp.tool()
    async def ingest(
        project: str,
        source: str,
        title: str = "",
        doi: str = "",
        authors: str = "",
        year: int | None = None,
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
    ) -> dict[str, Any]:
        """Ingest a paper into the RAG knowledge base. Auto-detects arXiv ID/URL, public PDF URL, or storage key."""
        clean_src = (source or "").strip()
        if not clean_src:
            return {"error": "Provide 'source' (arXiv ID, arXiv URL, PDF URL, or storage key)."}
        if _ARXIV_HINT.match(clean_src):
            return await rag_svc.ingest_arxiv(
                project=project,
                arxiv_id=clean_src,
                method=method,
                dataset_used=dataset_used,
                key_metrics=key_metrics,
                limitations=limitations,
            )
        if not title.strip():
            return {"error": "Provide 'title' when ingesting a direct PDF URL or storage key."}
        return await rag_svc.ingest_pdf(
            project=project,
            title=title,
            pdf_url_or_key=clean_src,
            doi=doi,
            authors=authors,
            year=year,
            method=method,
            dataset_used=dataset_used,
            key_metrics=key_metrics,
            limitations=limitations,
        )

    @mcp.tool()
    async def papers(
        action: str = "list",
        project: str = "all",
        paper_id: int | None = None,
        limit: int = 30,
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
    ) -> dict[str, Any]:
        """Manage stored papers. action: 'list' | 'get' | 'review' (update matrix fields) | 'delete'."""
        act = (action or "list").strip().lower()
        if act == "list":
            items = await db.list_papers(project_slug=project, limit=limit)
            return {"project": project, "count": len(items), "papers": items}
        if paper_id is None:
            return {"error": f"Provide 'paper_id' for action='{act}'."}
        if act == "get":
            item = await db.get_paper(paper_id)
            return item or {"error": f"Paper ID {paper_id} not found."}
        if act == "review":
            updated = await db.update_paper_review(
                paper_id=paper_id,
                method=method,
                dataset_used=dataset_used,
                key_metrics=key_metrics,
                limitations=limitations,
            )
            return updated or {"error": f"Paper ID {paper_id} not found."}
        if act == "delete":
            ok = await db.delete_paper(paper_id)
            return {"deleted": ok, "paper_id": paper_id}
        return {"error": f"Unsupported action '{action}'. Use list, get, review, or delete."}

    @mcp.tool()
    async def kb(
        query: str,
        project: str = "all",
        category: str = "",
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Semantic RAG search over ingested PDFs (single project, category, or 'all')."""
        return await rag_svc.search_kb(
            project=project,
            query=query,
            category=category,
            top_k=top_k,
        )

    @mcp.tool()
    async def refs(
        action: str = "list",
        project: str = "all",
        ref_id: int | None = None,
        paper_id: int | None = None,
        kind: str = "",
        query: str = "",
        title: str = "",
        repo_or_url: str = "",
        git_ref: str = "",
        file_path: str = "",
        notes: str = "",
        tags: list[str] | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """Manage code/model/dataset references linked to papers & projects. action: 'list' | 'save' | 'delete'."""
        act = (action or "list").strip().lower()
        if act == "list":
            items = await db.list_code_refs(
                project_slug=project,
                kind=kind,
                query_text=query,
                paper_id=paper_id,
                limit=limit,
            )
            return {"project": project, "count": len(items), "references": items}
        if act == "save":
            if not title.strip() or not repo_or_url.strip():
                return {"error": "Provide 'title' and 'repo_or_url' to save a reference."}
            target_project = "general" if project == "all" or not project.strip() else project
            return await db.save_code_ref(
                project_slug=target_project,
                title=title,
                repo_or_url=repo_or_url,
                kind=kind or "github",
                git_ref=git_ref,
                file_path=file_path,
                paper_id=paper_id,
                notes=notes,
                tags=tags,
            )
        if act == "delete":
            if ref_id is None:
                return {"error": "Provide 'ref_id' to delete a reference."}
            ok = await db.delete_code_ref(ref_id)
            return {"deleted": ok, "ref_id": ref_id}
        return {"error": f"Unsupported action '{action}'. Use list, save, or delete."}

    @mcp.tool()
    async def cite(
        paper_id: int | None = None,
        doi: str = "",
        arxiv_id: str = "",
        project: str = "",
        cite_key: str = "",
    ) -> dict[str, Any]:
        """Export verified BibTeX for a single paper_id/DOI/arXiv ID or an entire project."""
        if paper_id is not None:
            item = await db.get_paper(paper_id)
            if not item:
                return {"error": f"Paper ID {paper_id} not found."}
            bib = paper_svc.format_bibtex(
                title=item.get("title", ""),
                authors=item.get("authors", ""),
                year=item.get("year"),
                doi=item.get("doi", ""),
                url=item.get("url", ""),
                cite_key=cite_key,
            )
            return {"source": "database", "paper_id": paper_id, "bibtex": bib}
        if doi.strip():
            meta = await paper_svc.lookup_doi(doi)
            bib = paper_svc.format_bibtex(
                title=meta.get("title", ""),
                authors=meta.get("authors", ""),
                year=meta.get("year"),
                venue=meta.get("venue", ""),
                doi=meta.get("doi", ""),
                url=meta.get("url", ""),
                cite_key=cite_key,
            )
            return {"source": "crossref", "doi": meta.get("doi", ""), "bibtex": bib}
        if arxiv_id.strip():
            meta = await paper_svc.fetch_arxiv_metadata(arxiv_id)
            bib = paper_svc.format_bibtex(
                title=meta.get("title", ""),
                authors=meta.get("authors", ""),
                year=meta.get("year"),
                venue="arXiv",
                arxiv_id=meta.get("arxiv_id", ""),
                url=meta.get("url", ""),
                cite_key=cite_key,
            )
            return {"source": "arxiv", "arxiv_id": meta.get("arxiv_id", ""), "bibtex": bib}
        if project.strip():
            return await writer_svc.export_bibtex(project=project)
        return {"error": "Provide paper_id, doi, arxiv_id, or project."}
