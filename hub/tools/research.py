"""Research & Document Management MCP tools: paper search, DOI lookup, PDF ingestion, lifecycle, and RAG."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from hub.db import db
from hub.services import papers as paper_svc
from hub.services import rag as rag_svc


def register(mcp: FastMCP) -> None:
    """Attach research and document management tools to the unified FastMCP server."""

    @mcp.tool()
    async def search_papers(query: str, limit: int = 5, source: str = "all") -> dict[str, Any]:
        """Search academic papers across OpenAlex, Semantic Scholar, and arXiv (returns direct PDF URLs when available)."""
        return await paper_svc.search_papers(query=query, limit=limit, source=source)

    @mcp.tool()
    async def lookup_doi(doi: str) -> dict[str, Any]:
        """Look up verified bibliographic metadata for a DOI via CrossRef."""
        return await paper_svc.lookup_doi(doi)

    @mcp.tool()
    async def ingest_pdf(
        project: str,
        title: str,
        pdf_url_or_key: str,
        doi: str = "",
        authors: str = "",
        year: int | None = None,
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
    ) -> dict[str, Any]:
        """Store a PDF, extract chunks & embeddings, and record Literature Review Matrix fields."""
        return await rag_svc.ingest_pdf(
            project=project,
            title=title,
            pdf_url_or_key=pdf_url_or_key,
            doi=doi,
            authors=authors,
            year=year,
            method=method,
            dataset_used=dataset_used,
            key_metrics=key_metrics,
            limitations=limitations,
        )

    @mcp.tool()
    async def ingest_arxiv(
        project: str,
        arxiv_id: str,
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
    ) -> dict[str, Any]:
        """Fetch official arXiv metadata + PDF by arXiv ID or URL and ingest directly into RAG."""
        return await rag_svc.ingest_arxiv(
            project=project,
            arxiv_id=arxiv_id,
            method=method,
            dataset_used=dataset_used,
            key_metrics=key_metrics,
            limitations=limitations,
        )

    @mcp.tool()
    async def cite_bibtex(
        paper_id: int | None = None,
        doi: str = "",
        arxiv_id: str = "",
        cite_key: str = "",
    ) -> dict[str, Any]:
        """Generate a verified BibTeX citation from a single stored paper_id, DOI (CrossRef), or arXiv ID."""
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

        return {"error": "Provide paper_id, doi, or arxiv_id."}

    @mcp.tool()
    async def list_papers(project: str = "all", limit: int = 30) -> dict[str, Any]:
        """List ingested documents/papers in a project (or 'all' across all projects)."""
        items = await db.list_papers(project_slug=project, limit=limit)
        return {"project": project, "count": len(items), "papers": items}

    @mcp.tool()
    async def get_paper(paper_id: int) -> dict[str, Any]:
        """Get full details, summary, review matrix fields, and storage key for an ingested document."""
        item = await db.get_paper(paper_id)
        if not item:
            return {"error": f"Paper ID {paper_id} not found."}
        return item

    @mcp.tool()
    async def delete_paper(paper_id: int) -> dict[str, Any]:
        """Delete an ingested document and its vector chunks from the database."""
        ok = await db.delete_paper(paper_id)
        return {"deleted": ok, "paper_id": paper_id}

    @mcp.tool()
    async def search_kb(
        query: str,
        project: str = "all",
        category: str = "",
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Semantic RAG search over ingested PDFs (within one project, by category, or 'all')."""
        return await rag_svc.search_kb(
            project=project,
            query=query,
            category=category,
            top_k=top_k,
        )

    @mcp.tool()
    async def save_code_ref(
        project: str,
        title: str,
        repo_or_url: str,
        kind: str = "github",
        git_ref: str = "",
        file_path: str = "",
        paper_id: int | None = None,
        notes: str = "",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Save a verified code/model/dataset reference (GitHub repo + commit SHA, HuggingFace, etc.) linked to a project or paper."""
        return await db.save_code_ref(
            project_slug=project,
            title=title,
            repo_or_url=repo_or_url,
            kind=kind,
            git_ref=git_ref,
            file_path=file_path,
            paper_id=paper_id,
            notes=notes,
            tags=tags,
        )

    @mcp.tool()
    async def list_code_refs(
        project: str = "all",
        kind: str = "",
        query: str = "",
        paper_id: int | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """List and search saved code references (GitHub repos, HuggingFace models, pinned files) across projects or for a paper."""
        items = await db.list_code_refs(
            project_slug=project,
            kind=kind,
            query_text=query,
            paper_id=paper_id,
            limit=limit,
        )
        return {"project": project, "count": len(items), "references": items}

    @mcp.tool()
    async def delete_code_ref(ref_id: int) -> dict[str, Any]:
        """Delete a saved code reference by ID."""
        ok = await db.delete_code_ref(ref_id)
        return {"deleted": ok, "ref_id": ref_id}
