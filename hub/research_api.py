"""REST management API for Pluxa Research Console (/api/research/*)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from hub.config import get_settings
from hub.db import db
from hub.server import LOADED_PLUGINS
from hub.services import papers as paper_svc
from hub.services import rag as rag_svc
from hub.services import writer as writer_svc
from hub.storage import build_storage

router = APIRouter(prefix="/api/research", tags=["research"])

_ARXIV_HINT = re.compile(
    r"^(?:arxiv:|https?://(?:www\.)?arxiv\.org/|\d{4}\.\d{4,5}(?:v\d+)?$)",
    re.IGNORECASE,
)


class ProjectUpsert(BaseModel):
    slug: str = Field(..., min_length=1, max_length=64)
    name: str = ""
    category: str = "research"
    status: str = "active"
    description: str = ""
    tags: list[str] = Field(default_factory=list)


class PaperSearchReq(BaseModel):
    query: str = ""
    doi: str = ""
    source: str = "all"
    limit: int = Field(default=8, ge=1, le=20)


class PaperIngestReq(BaseModel):
    project: str = "general"
    source: str = Field(..., min_length=1)
    title: str = ""
    doi: str = ""
    authors: str = ""
    year: int | None = None
    method: str = ""
    dataset_used: str = ""
    key_metrics: str = ""
    limitations: str = ""


class PaperUpdateReq(BaseModel):
    title: str | None = None
    authors: str | None = None
    year: int | None = None
    doi: str | None = None
    url: str | None = None
    summary: str | None = None
    method: str | None = None
    dataset_used: str | None = None
    key_metrics: str | None = None
    limitations: str | None = None


class KbSearchReq(BaseModel):
    query: str = Field(..., min_length=1)
    project: str = "all"
    category: str = ""
    top_k: int = Field(default=8, ge=1, le=25)


class RefCreateReq(BaseModel):
    project: str = "general"
    title: str = Field(..., min_length=1)
    repo_or_url: str = Field(..., min_length=1)
    kind: str = "github"
    git_ref: str = ""
    file_path: str = ""
    paper_id: int | None = None
    notes: str = ""
    tags: list[str] = Field(default_factory=list)


class DatasetUpsertReq(BaseModel):
    slug: str = Field(..., min_length=1, max_length=80)
    project: str = "general"
    name: str = Field(..., min_length=1)
    location: str = "kaggle"
    kaggle_ref: str = ""
    mount_path: str = ""
    fmt: str = "csv"
    num_samples: int = 0
    num_classes: int = 0
    size_mb: float = 0.0
    description: str = ""


class NoteCreateReq(BaseModel):
    project: str = "general"
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    author_ai: str = "console"
    tags: list[str] = Field(default_factory=list)


class NoteUpdateReq(BaseModel):
    title: str | None = None
    content: str | None = None
    tags: list[str] | None = None


class WriteReq(BaseModel):
    kind: str = "matrix"
    project: str = "general"
    fmt: str = "markdown"
    template: str = "ieee"
    title: str = ""
    authors: str = "Author Name"
    metrics: list[str] | None = None
    caption: str = "Experimental Results Comparison"
    tex_source: str = ""


# ------------------------------------------------------------------
# Overview & Projects
# ------------------------------------------------------------------


@router.get("/overview")
async def get_overview() -> dict[str, Any]:
    settings = get_settings()
    projects = await db.list_projects()
    counts = await db.get_overview_counts()
    return {
        "ok": True,
        "service": "pluxa-research",
        "version": "0.4.0",
        "mode": settings.extension_mode,
        "plugins": list(LOADED_PLUGINS),
        "counts": counts,
        "projects": projects,
    }


@router.get("/projects")
async def list_projects(
    category: str = Query(""),
    status: str = Query(""),
) -> dict[str, Any]:
    items = await db.list_projects(category=category, status=status)
    return {"ok": True, "count": len(items), "projects": items}


@router.post("/projects")
async def upsert_project(payload: ProjectUpsert) -> dict[str, Any]:
    item = await db.ensure_project(
        slug=payload.slug,
        name=payload.name or payload.slug.replace("_", " ").replace("-", " ").title(),
        category=payload.category,
        status=payload.status,
        description=payload.description,
        tags=payload.tags,
    )
    return {"ok": True, "project": item}


@router.delete("/projects/{slug}")
async def delete_project(slug: str) -> dict[str, Any]:
    if slug.strip().lower() == "general":
        raise HTTPException(status_code=400, detail="Default project 'general' cannot be deleted.")
    deleted = await db.delete_project(slug)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Project '{slug}' not found.")
    return {"ok": True, "deleted": True, "slug": slug}


# ------------------------------------------------------------------
# Papers, Live Academic Search, Ingest & PDF Upload
# ------------------------------------------------------------------


@router.get("/papers")
async def list_papers(
    project: str = Query("all"),
    q: str = Query(""),
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    items = await db.list_papers(project_slug=project, limit=limit, query_text=q)
    return {"ok": True, "project": project, "count": len(items), "papers": items}


@router.post("/papers/search")
async def search_papers(payload: PaperSearchReq) -> dict[str, Any]:
    try:
        if payload.doi.strip():
            meta = await paper_svc.lookup_doi(payload.doi)
            return {"ok": True, "mode": "doi", "results": [meta], "papers": [meta]}
        if not payload.query.strip():
            raise HTTPException(status_code=400, detail="Provide a search query or DOI.")
        src = "semantic_scholar" if payload.source.strip().lower() == "semantic" else payload.source.strip().lower()
        data = await paper_svc.search_papers(
            query=payload.query,
            limit=payload.limit,
            source=src,
        )
        return {"ok": True, "mode": "search", "results": data.get("papers", []), **data}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Academic search failed: {exc}") from exc


@router.post("/papers/ingest")
async def ingest_paper(payload: PaperIngestReq) -> dict[str, Any]:
    src = payload.source.strip()
    try:
        if _ARXIV_HINT.match(src):
            res = await rag_svc.ingest_arxiv(
                project=payload.project,
                arxiv_id=src,
                method=payload.method,
                dataset_used=payload.dataset_used,
                key_metrics=payload.key_metrics,
                limitations=payload.limitations,
            )
            return {"ok": True, **res}
        if not payload.title.strip():
            raise HTTPException(status_code=400, detail="Title is required when ingesting a PDF URL.")
        res = await rag_svc.ingest_pdf(
            project=payload.project,
            title=payload.title.strip(),
            pdf_url_or_key=src,
            doi=payload.doi.strip(),
            authors=payload.authors.strip(),
            year=payload.year,
            method=payload.method.strip(),
            dataset_used=payload.dataset_used.strip(),
            key_metrics=payload.key_metrics.strip(),
            limitations=payload.limitations.strip(),
        )
        return {"ok": True, **res}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Ingest failed: {exc}") from exc


@router.post("/papers/upload")
async def upload_paper_pdf(
    file: UploadFile = File(...),
    project: str = Form("general"),
    title: str = Form(""),
    authors: str = Form(""),
    year: str = Form(""),
    doi: str = Form(""),
    method: str = Form(""),
    dataset_used: str = Form(""),
    key_metrics: str = Form(""),
    limitations: str = Form(""),
) -> dict[str, Any]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF exceeds 50 MB limit.")

    filename = (file.filename or "paper.pdf").replace("/", "_").replace("..", "")
    digest = hashlib.sha256(content).hexdigest()[:12]
    clean_proj = (project or "general").strip().lower().replace(" ", "_") or "general"
    key = f"papers/{clean_proj}/{digest}_{filename}"
    store = build_storage()
    store.save(key, content)

    resolved_title = title.strip() or re.sub(r"\.pdf$", "", filename, flags=re.IGNORECASE).replace("_", " ").strip()
    parsed_year: int | None = None
    if year.strip().isdigit():
        parsed_year = int(year.strip())

    try:
        res = await rag_svc.ingest_pdf(
            project=clean_proj,
            title=resolved_title,
            pdf_url_or_key=key,
            doi=doi.strip(),
            authors=authors.strip(),
            year=parsed_year,
            method=method.strip(),
            dataset_used=dataset_used.strip(),
            key_metrics=key_metrics.strip(),
            limitations=limitations.strip(),
            storage=store,
        )
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to process PDF: {exc}") from exc


@router.get("/papers/{paper_id}")
async def get_paper(paper_id: int) -> dict[str, Any]:
    item = await db.get_paper(paper_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found.")
    linked_refs = await db.list_code_refs(project_slug="all", paper_id=paper_id, limit=50)
    return {"ok": True, "paper": item, "references": linked_refs}


@router.patch("/papers/{paper_id}")
async def update_paper(paper_id: int, payload: PaperUpdateReq) -> dict[str, Any]:
    updated = await db.update_paper_fields(
        paper_id,
        title=payload.title,
        authors=payload.authors,
        year=payload.year,
        doi=payload.doi,
        url=payload.url,
        summary=payload.summary,
        method=payload.method,
        dataset_used=payload.dataset_used,
        key_metrics=payload.key_metrics,
        limitations=payload.limitations,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found.")
    return {"ok": True, "paper": updated}


@router.get("/papers/{paper_id}/bibtex")
async def get_paper_bibtex(paper_id: int) -> dict[str, Any]:
    item = await db.get_paper(paper_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found.")
    bib = paper_svc.format_bibtex(
        title=item.get("title", ""),
        authors=item.get("authors", ""),
        year=item.get("year"),
        doi=item.get("doi", ""),
        url=item.get("url", ""),
    )
    return {"ok": True, "paper_id": paper_id, "bibtex": bib}


@router.delete("/papers/{paper_id}")
async def delete_paper(paper_id: int) -> dict[str, Any]:
    deleted = await db.delete_paper(paper_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found.")
    return {"ok": True, "deleted": True, "paper_id": paper_id}


# ------------------------------------------------------------------
# Knowledge Base Semantic / Keyword RAG Search
# ------------------------------------------------------------------


@router.post("/kb/search")
async def search_kb(payload: KbSearchReq) -> dict[str, Any]:
    data = await rag_svc.search_kb(
        project=payload.project,
        query=payload.query,
        category=payload.category,
        top_k=payload.top_k,
    )
    return {"ok": True, **data}


# ------------------------------------------------------------------
# Code, Model & Dataset References
# ------------------------------------------------------------------


@router.get("/refs")
async def list_refs(
    project: str = Query("all"),
    kind: str = Query(""),
    q: str = Query(""),
    paper_id: int | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    items = await db.list_code_refs(
        project_slug=project,
        kind=kind,
        query_text=q,
        paper_id=paper_id,
        limit=limit,
    )
    return {"ok": True, "project": project, "count": len(items), "references": items}


@router.post("/refs")
async def create_ref(payload: RefCreateReq) -> dict[str, Any]:
    target_project = "general" if payload.project in ("", "all") else payload.project
    item = await db.save_code_ref(
        project_slug=target_project,
        title=payload.title,
        repo_or_url=payload.repo_or_url,
        kind=payload.kind,
        git_ref=payload.git_ref,
        file_path=payload.file_path,
        paper_id=payload.paper_id,
        notes=payload.notes,
        tags=payload.tags,
    )
    return {"ok": True, "reference": item}


@router.delete("/refs/{ref_id}")
async def delete_ref(ref_id: int) -> dict[str, Any]:
    deleted = await db.delete_code_ref(ref_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Reference {ref_id} not found.")
    return {"ok": True, "deleted": True, "ref_id": ref_id}


# ------------------------------------------------------------------
# Dataset Catalog
# ------------------------------------------------------------------


@router.get("/datasets")
async def list_datasets(
    project: str = Query("all"),
    location: str = Query(""),
) -> dict[str, Any]:
    items = await db.list_datasets(project_slug=project, location=location)
    return {"ok": True, "count": len(items), "datasets": items}


@router.post("/datasets")
async def upsert_dataset(payload: DatasetUpsertReq) -> dict[str, Any]:
    target_project = "general" if payload.project in ("", "all") else payload.project
    item = await db.upsert_dataset(
        slug=payload.slug,
        project_slug=target_project,
        name=payload.name,
        location=payload.location,
        kaggle_ref=payload.kaggle_ref,
        mount_path=payload.mount_path,
        fmt=payload.fmt,
        num_samples=payload.num_samples,
        num_classes=payload.num_classes,
        size_mb=payload.size_mb,
        description=payload.description,
    )
    return {"ok": True, "dataset": item}


@router.delete("/datasets/{slug}")
async def delete_dataset(slug: str) -> dict[str, Any]:
    deleted = await db.delete_dataset(slug)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Dataset '{slug}' not found.")
    return {"ok": True, "deleted": True, "slug": slug}


# ------------------------------------------------------------------
# Shared Cross-AI Memory Notes
# ------------------------------------------------------------------


@router.get("/notes")
async def list_notes(
    project: str = Query("all"),
    q: str = Query(""),
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    items = await db.list_notes(project_slug=project, limit=limit, query_text=q)
    return {"ok": True, "project": project, "count": len(items), "notes": items}


@router.post("/notes")
async def create_note(payload: NoteCreateReq) -> dict[str, Any]:
    target_project = "general" if payload.project in ("", "all") else payload.project
    item = await db.save_note(
        project_slug=target_project,
        title=payload.title.strip(),
        content=payload.content.strip(),
        author_ai=payload.author_ai.strip() or "console",
        tags=payload.tags,
    )
    return {"ok": True, "note": item}


@router.patch("/notes/{note_id}")
async def update_note(note_id: int, payload: NoteUpdateReq) -> dict[str, Any]:
    updated = await db.update_note(
        note_id=note_id,
        title=payload.title,
        content=payload.content,
        tags=payload.tags,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found.")
    return {"ok": True, "note": updated}


@router.delete("/notes/{note_id}")
async def delete_note(note_id: int) -> dict[str, Any]:
    deleted = await db.delete_note(note_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found.")
    return {"ok": True, "deleted": True, "note_id": note_id}


# ------------------------------------------------------------------
# Academic Writer & Export
# ------------------------------------------------------------------


@router.post("/write")
async def run_writer(payload: WriteReq) -> dict[str, Any]:
    kind = (payload.kind or "matrix").strip().lower()
    proj = "all" if payload.project in ("", "all") else payload.project
    if kind == "matrix":
        data = await writer_svc.build_paper_matrix(project=proj, fmt=payload.fmt)
        return {"ok": True, "kind": "matrix", "content": data.get("table", ""), **data}
    if kind == "bibtex":
        data = await writer_svc.export_bibtex(project=proj)
        return {"ok": True, "kind": "bibtex", "content": data.get("bibtex", ""), **data}
    if kind == "table":
        data = await writer_svc.build_exp_table(
            project=proj,
            metrics=payload.metrics,
            fmt=payload.fmt if payload.fmt in ("latex", "markdown") else "latex",
            caption=payload.caption,
        )
        return {"ok": True, "kind": "table", "content": data.get("table", ""), **data}
    if kind == "manuscript":
        ms_proj = "general" if proj == "all" else proj
        data = await writer_svc.build_latex_manuscript(
            project=ms_proj,
            template=payload.template,
            title=payload.title,
            authors=payload.authors,
        )
        return {"ok": True, "kind": "manuscript", "content": data.get("tex", ""), **data}
    if kind == "check":
        if not payload.tex_source.strip():
            raise HTTPException(status_code=400, detail="Provide LaTeX source to check.")
        data = writer_svc.check_latex(payload.tex_source)
        return {"ok": True, "kind": "check", **data}
    raise HTTPException(
        status_code=400,
        detail=f"Unsupported writer kind '{payload.kind}'. Use matrix, bibtex, table, manuscript, or check.",
    )
