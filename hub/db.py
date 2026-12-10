"""Async PostgreSQL + pgvector repository for MCP Hub."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import asyncpg

from hub.config import get_settings


def _vec_literal(embedding: list[float] | None) -> str | None:
    if not embedding:
        return None
    return "[" + ",".join(f"{float(v):.6f}" for v in embedding) + "]"


def _decode_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


class Database:
    """Async PostgreSQL connection pool and domain queries."""

    def __init__(self) -> None:
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        if self.pool is not None:
            return
        settings = get_settings()
        self.pool = await asyncpg.create_pool(
            dsn=settings.database_url,
            min_size=1,
            max_size=10,
        )
        await self.pool.execute(
            """
            CREATE TABLE IF NOT EXISTS code_references (
                id SERIAL PRIMARY KEY,
                project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
                paper_id INT REFERENCES papers(id) ON DELETE SET NULL,
                kind TEXT NOT NULL DEFAULT 'github',
                title TEXT NOT NULL,
                repo_or_url TEXT NOT NULL,
                git_ref TEXT DEFAULT '',
                file_path TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                tags TEXT[] DEFAULT '{}',
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_code_refs_project ON code_references(project_slug, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_code_refs_paper ON code_references(paper_id);

            CREATE TABLE IF NOT EXISTS manuscripts (
                id SERIAL PRIMARY KEY,
                project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
                title TEXT NOT NULL,
                venue TEXT DEFAULT '',
                template TEXT NOT NULL DEFAULT 'ieee',
                status TEXT NOT NULL DEFAULT 'drafting',
                round TEXT NOT NULL DEFAULT 'R0',
                deadline TEXT DEFAULT '',
                authors TEXT DEFAULT '',
                repo_ref TEXT DEFAULT '',
                tex_source TEXT NOT NULL DEFAULT '',
                bibtex_source TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_manuscripts_project ON manuscripts(project_slug, updated_at DESC);

            CREATE TABLE IF NOT EXISTS review_comments (
                id SERIAL PRIMARY KEY,
                manuscript_id INT NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
                project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
                round TEXT NOT NULL DEFAULT 'R1',
                reviewer TEXT NOT NULL DEFAULT 'Reviewer 1',
                category TEXT NOT NULL DEFAULT 'other',
                severity TEXT NOT NULL DEFAULT 'major',
                status TEXT NOT NULL DEFAULT 'open',
                comment TEXT NOT NULL,
                response TEXT DEFAULT '',
                changes_made TEXT DEFAULT '',
                evidence_ref TEXT DEFAULT '',
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_reviews_manuscript ON review_comments(manuscript_id, status, id ASC);
            CREATE INDEX IF NOT EXISTS idx_chunks_fts ON chunks USING gin (to_tsvector('english', content));
            """
        )

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    def _require_pool(self) -> asyncpg.Pool:
        if self.pool is None:
            raise RuntimeError("Database pool is not connected.")
        return self.pool

    # ------------------------------------------------------------------
    # Projects (with category, status, and tags)
    # ------------------------------------------------------------------

    async def ensure_project(
        self,
        slug: str,
        name: str | None = None,
        description: str = "",
        category: str = "research",
        status: str = "active",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        pool = self._require_pool()
        clean_slug = slug.strip().lower().replace(" ", "_") or "general"
        clean_cat = (category or "research").strip().lower()
        clean_status = (status or "active").strip().lower()
        row = await pool.fetchrow(
            """
            INSERT INTO projects (slug, name, category, status, description, tags)
            VALUES ($1, $2, $3, $4, $5, $6)
            ON CONFLICT (slug) DO UPDATE
            SET name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE projects.name END,
                category = CASE WHEN EXCLUDED.category <> '' THEN EXCLUDED.category ELSE projects.category END,
                status = CASE WHEN EXCLUDED.status <> '' THEN EXCLUDED.status ELSE projects.status END,
                description = CASE WHEN EXCLUDED.description <> '' THEN EXCLUDED.description ELSE projects.description END,
                tags = CASE WHEN array_length(EXCLUDED.tags, 1) > 0 THEN EXCLUDED.tags ELSE projects.tags END
            RETURNING id, slug, name, category, status, description, tags, created_at
            """,
            clean_slug,
            name or clean_slug.replace("_", " ").title(),
            clean_cat,
            clean_status,
            description,
            tags or [],
        )
        return dict(row)

    async def list_projects(self, category: str = "", status: str = "") -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            """
            SELECT p.slug, p.name, p.category, p.status, p.description, p.tags, p.created_at,
                   (SELECT COUNT(*) FROM papers WHERE project_slug = p.slug) AS paper_count,
                   (SELECT COUNT(*) FROM datasets WHERE project_slug = p.slug) AS dataset_count,
                   (SELECT COUNT(*) FROM notes WHERE project_slug = p.slug) AS note_count,
                   (SELECT COUNT(*) FROM code_references WHERE project_slug = p.slug) AS ref_count,
                   (SELECT COUNT(*) FROM experiments WHERE project_slug = p.slug) AS exp_count
            FROM projects p
            WHERE ($1 = '' OR p.category = $1)
              AND ($2 = '' OR p.status = $2)
            ORDER BY p.created_at DESC
            """,
            category.strip().lower(),
            status.strip().lower(),
        )
        return [dict(r) for r in rows]

    async def delete_project(self, slug: str) -> bool:
        clean = slug.strip().lower()
        if not clean or clean == "general":
            return False
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM projects WHERE slug = $1", clean)
        return res.endswith("1")

    # ------------------------------------------------------------------
    # Shared Cross-AI Memory Notes
    # ------------------------------------------------------------------

    async def save_note(
        self,
        project_slug: str,
        title: str,
        content: str,
        author_ai: str = "unknown",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            INSERT INTO notes (project_slug, title, content, author_ai, tags)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id, project_slug, title, content, author_ai, tags, created_at, updated_at
            """,
            proj["slug"],
            title,
            content,
            author_ai,
            tags or [],
        )
        return dict(row)

    async def list_notes(
        self,
        project_slug: str = "all",
        limit: int = 20,
        query_text: str = "",
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        clean_proj = (project_slug or "all").strip().lower()
        q = f"%{(query_text or '').strip()}%"
        rows = await pool.fetch(
            """
            SELECT id, project_slug, title, content, author_ai, tags, created_at, updated_at
            FROM notes
            WHERE ($1 = 'all' OR project_slug = $1)
              AND ($2 = '%%' OR title ILIKE $2 OR content ILIKE $2 OR author_ai ILIKE $2)
            ORDER BY updated_at DESC NULLS LAST, created_at DESC
            LIMIT $3
            """,
            clean_proj,
            q,
            max(1, min(limit, 200)),
        )
        return [dict(r) for r in rows]

    async def update_note(
        self,
        note_id: int,
        title: str | None = None,
        content: str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE notes
            SET title = COALESCE($2, title),
                content = COALESCE($3, content),
                tags = COALESCE($4, tags),
                updated_at = NOW()
            WHERE id = $1
            RETURNING id, project_slug, title, content, author_ai, tags, created_at, updated_at
            """,
            note_id,
            title,
            content,
            tags,
        )
        return dict(row) if row else None

    async def delete_note(self, note_id: int) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM notes WHERE id = $1", note_id)
        return res.endswith("1")

    # ------------------------------------------------------------------
    # Papers, Literature Review Matrix & RAG Chunks
    # ------------------------------------------------------------------

    async def save_paper(
        self,
        project_slug: str,
        title: str,
        authors: str = "",
        year: int | None = None,
        doi: str = "",
        url: str = "",
        abstract: str = "",
        summary: str = "",
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
        storage_key: str = "",
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            INSERT INTO papers (
                project_slug, title, authors, year, doi, url, abstract, summary,
                method, dataset_used, key_metrics, limitations, storage_key
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
            RETURNING id, project_slug, title, authors, year, doi, url, summary,
                      method, dataset_used, key_metrics, limitations, storage_key, created_at
            """,
            proj["slug"],
            title,
            authors,
            year,
            doi,
            url,
            abstract,
            summary,
            method,
            dataset_used,
            key_metrics,
            limitations,
            storage_key,
        )
        return dict(row)

    async def update_paper_review(
        self,
        paper_id: int,
        method: str = "",
        dataset_used: str = "",
        key_metrics: str = "",
        limitations: str = "",
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE papers
            SET method = CASE WHEN $2 <> '' THEN $2 ELSE method END,
                dataset_used = CASE WHEN $3 <> '' THEN $3 ELSE dataset_used END,
                key_metrics = CASE WHEN $4 <> '' THEN $4 ELSE key_metrics END,
                limitations = CASE WHEN $5 <> '' THEN $5 ELSE limitations END
            WHERE id = $1
            RETURNING id, project_slug, title, authors, year, doi, method, dataset_used, key_metrics, limitations
            """,
            paper_id,
            method,
            dataset_used,
            key_metrics,
            limitations,
        )
        return dict(row) if row else None

    async def update_paper_fields(
        self,
        paper_id: int,
        *,
        title: str | None = None,
        authors: str | None = None,
        year: int | None = None,
        doi: str | None = None,
        url: str | None = None,
        summary: str | None = None,
        method: str | None = None,
        dataset_used: str | None = None,
        key_metrics: str | None = None,
        limitations: str | None = None,
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE papers
            SET title = COALESCE($2, title),
                authors = COALESCE($3, authors),
                year = COALESCE($4, year),
                doi = COALESCE($5, doi),
                url = COALESCE($6, url),
                summary = COALESCE($7, summary),
                method = COALESCE($8, method),
                dataset_used = COALESCE($9, dataset_used),
                key_metrics = COALESCE($10, key_metrics),
                limitations = COALESCE($11, limitations)
            WHERE id = $1
            RETURNING id, project_slug, title, authors, year, doi, url, abstract, summary,
                      method, dataset_used, key_metrics, limitations, storage_key, created_at
            """,
            paper_id,
            title,
            authors,
            year,
            doi,
            url,
            summary,
            method,
            dataset_used,
            key_metrics,
            limitations,
        )
        return dict(row) if row else None

    async def list_papers(
        self,
        project_slug: str = "all",
        limit: int = 50,
        query_text: str = "",
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        clean_proj = (project_slug or "all").strip().lower()
        q = f"%{(query_text or '').strip()}%"
        rows = await pool.fetch(
            """
            SELECT p.id, p.project_slug, p.title, p.authors, p.year, p.doi, p.url, p.summary,
                   p.method, p.dataset_used, p.key_metrics, p.limitations, p.storage_key, p.created_at,
                   (SELECT COUNT(*) FROM chunks c WHERE c.paper_id = p.id) AS chunk_count
            FROM papers p
            WHERE ($1 = 'all' OR p.project_slug = $1)
              AND ($2 = '%%' OR p.title ILIKE $2 OR p.authors ILIKE $2 OR p.method ILIKE $2 OR p.dataset_used ILIKE $2 OR p.doi ILIKE $2)
            ORDER BY p.year DESC NULLS LAST, p.id DESC
            LIMIT $3
            """,
            clean_proj,
            q,
            max(1, min(limit, 200)),
        )
        return [dict(r) for r in rows]

    async def get_paper(self, paper_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            SELECT p.id, p.project_slug, p.title, p.authors, p.year, p.doi, p.url, p.abstract, p.summary,
                   p.method, p.dataset_used, p.key_metrics, p.limitations, p.storage_key, p.created_at,
                   (SELECT COUNT(*) FROM chunks c WHERE c.paper_id = p.id) AS chunk_count
            FROM papers p
            WHERE p.id = $1
            """,
            paper_id,
        )
        return dict(row) if row else None

    async def delete_paper(self, paper_id: int) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM papers WHERE id = $1", paper_id)
        return res.endswith("1")

    async def find_duplicate_paper(
        self,
        project_slug: str,
        *,
        doi: str = "",
        url: str = "",
        title: str = "",
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        clean_proj = (project_slug or "general").strip().lower().replace(" ", "_") or "general"
        clean_doi = doi.strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        clean_url = url.strip()
        clean_title = " ".join(title.split()).lower()
        if not (clean_doi or clean_url or clean_title):
            return None
        row = await pool.fetchrow(
            """
            SELECT p.id, p.project_slug, p.title, p.authors, p.year, p.doi, p.url, p.summary,
                   p.method, p.dataset_used, p.key_metrics, p.limitations, p.storage_key, p.created_at,
                   (SELECT COUNT(*) FROM chunks c WHERE c.paper_id = p.id) AS chunk_count
            FROM papers p
            WHERE p.project_slug = $1
              AND (
                    ($2 <> '' AND LOWER(TRIM(p.doi)) = $2)
                 OR ($3 <> '' AND TRIM(p.url) = $3)
                 OR ($4 <> '' AND LOWER(TRIM(p.title)) = $4)
              )
            ORDER BY p.id ASC
            LIMIT 1
            """,
            clean_proj,
            clean_doi,
            clean_url,
            clean_title,
        )
        return dict(row) if row else None

    # ------------------------------------------------------------------
    # Code References (Paper <-> GitHub / HuggingFace / Docs)
    # ------------------------------------------------------------------

    async def save_code_ref(
        self,
        project_slug: str,
        title: str,
        repo_or_url: str,
        kind: str = "github",
        git_ref: str = "",
        file_path: str = "",
        paper_id: int | None = None,
        notes: str = "",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        clean_kind = (kind or "github").strip().lower() or "github"
        row = await pool.fetchrow(
            """
            INSERT INTO code_references (
                project_slug, paper_id, kind, title, repo_or_url, git_ref, file_path, notes, tags
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            RETURNING id, project_slug, paper_id, kind, title, repo_or_url,
                      git_ref, file_path, notes, tags, created_at
            """,
            proj["slug"],
            paper_id,
            clean_kind,
            title.strip(),
            repo_or_url.strip(),
            (git_ref or "").strip(),
            (file_path or "").strip(),
            (notes or "").strip(),
            tags or [],
        )
        return dict(row)

    async def list_code_refs(
        self,
        project_slug: str = "all",
        kind: str = "",
        query_text: str = "",
        paper_id: int | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        q = f"%{(query_text or '').strip()}%"
        rows = await pool.fetch(
            """
            SELECT c.id, c.project_slug, c.paper_id, p.title AS paper_title,
                   c.kind, c.title, c.repo_or_url, c.git_ref, c.file_path,
                   c.notes, c.tags, c.created_at
            FROM code_references c
            LEFT JOIN papers p ON p.id = c.paper_id
            WHERE ($1 = 'all' OR c.project_slug = $1)
              AND ($2 = '' OR c.kind = $2)
              AND ($3::int IS NULL OR c.paper_id = $3)
              AND ($4 = '%%' OR c.title ILIKE $4 OR c.repo_or_url ILIKE $4 OR c.notes ILIKE $4)
            ORDER BY c.created_at DESC, c.id DESC
            LIMIT $5
            """,
            project_slug,
            (kind or "").strip().lower(),
            paper_id,
            q,
            max(1, min(limit, 100)),
        )
        return [dict(r) for r in rows]

    async def delete_code_ref(self, ref_id: int) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM code_references WHERE id = $1", ref_id)
        return res.endswith("1")

    # ------------------------------------------------------------------
    # Dynamic Multi-LLM Providers
    # ------------------------------------------------------------------

    async def upsert_llm_provider(
        self,
        name: str,
        base_url: str,
        default_model: str,
        api_key_env: str,
        embed_model: str = "",
    ) -> dict[str, Any]:
        pool = self._require_pool()
        clean = name.strip().lower()
        row = await pool.fetchrow(
            """
            INSERT INTO llm_providers (name, base_url, default_model, embed_model, api_key_env, enabled)
            VALUES ($1, $2, $3, $4, $5, TRUE)
            ON CONFLICT (name) DO UPDATE
            SET base_url = EXCLUDED.base_url,
                default_model = EXCLUDED.default_model,
                embed_model = EXCLUDED.embed_model,
                api_key_env = EXCLUDED.api_key_env,
                enabled = TRUE
            RETURNING name, base_url, default_model, embed_model, api_key_env, enabled
            """,
            clean,
            base_url.rstrip("/"),
            default_model,
            embed_model,
            api_key_env.strip().upper(),
        )
        return dict(row)

    async def list_llm_providers(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            "SELECT name, base_url, default_model, embed_model, api_key_env, enabled FROM llm_providers ORDER BY name"
        )
        return [dict(r) for r in rows]

    async def save_chunks(
        self,
        paper_id: int,
        project_slug: str,
        chunks: list[str],
        embeddings: list[list[float] | None],
    ) -> int:
        pool = self._require_pool()
        records = [
            (paper_id, project_slug, idx, text, _vec_literal(emb))
            for idx, (text, emb) in enumerate(zip(chunks, embeddings))
        ]
        async with pool.acquire() as conn:
            await conn.executemany(
                """
                INSERT INTO chunks (paper_id, project_slug, chunk_index, content, embedding)
                VALUES ($1, $2, $3, $4, $5::vector)
                """,
                records,
            )
        return len(records)

    async def search_chunks(
        self,
        project_slug: str,
        query_text: str,
        query_embedding: list[float] | None = None,
        category: str = "",
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Vector search with optional project ('all' for cross-project) and category filter."""
        pool = self._require_pool()
        clean_proj = (project_slug or "all").strip().lower()
        clean_cat = category.strip().lower()

        if query_embedding:
            vec = _vec_literal(query_embedding)
            rows = await pool.fetch(
                """
                SELECT c.id, c.paper_id, c.project_slug, p.title AS paper_title, p.doi, p.year,
                       c.chunk_index, c.content,
                       1 - (c.embedding <=> $2::vector) AS score
                FROM chunks c
                JOIN papers p ON p.id = c.paper_id
                JOIN projects pr ON pr.slug = c.project_slug
                WHERE ($1 = 'all' OR c.project_slug = $1)
                  AND ($3 = '' OR pr.category = $3)
                  AND c.embedding IS NOT NULL
                ORDER BY c.embedding <=> $2::vector ASC
                LIMIT $4
                """,
                clean_proj,
                vec,
                clean_cat,
                top_k,
            )
            if rows:
                return [dict(r) for r in rows]

        # Ranked PostgreSQL Full-Text Search (handles multi-word natural queries without external API keys)
        clean_q = " ".join((query_text or "").split())
        if clean_q:
            rows = await pool.fetch(
                """
                SELECT c.id, c.paper_id, c.project_slug, p.title AS paper_title, p.doi, p.year,
                       c.chunk_index, c.content,
                       LEAST(1.0, ts_rank_cd(to_tsvector('english', c.content), plainto_tsquery('english', $2)) * 2.0 + 0.35) AS score
                FROM chunks c
                JOIN papers p ON p.id = c.paper_id
                JOIN projects pr ON pr.slug = c.project_slug
                WHERE ($1 = 'all' OR c.project_slug = $1)
                  AND ($3 = '' OR pr.category = $3)
                  AND to_tsvector('english', c.content) @@ plainto_tsquery('english', $2)
                ORDER BY score DESC, c.id DESC
                LIMIT $4
                """,
                clean_proj,
                clean_q,
                clean_cat,
                top_k,
            )
            if rows:
                return [dict(r) for r in rows]

        # Multi-token substring fallback for non-English terms, model names, or partial symbols
        tokens = [t for t in clean_q.split() if len(t) >= 2][:6]
        patterns = [f"%{t}%" for t in tokens] if tokens else [f"%{clean_q}%"]
        rows = await pool.fetch(
            """
            SELECT c.id, c.paper_id, c.project_slug, p.title AS paper_title, p.doi, p.year,
                   c.chunk_index, c.content, 0.45 AS score
            FROM chunks c
            JOIN papers p ON p.id = c.paper_id
            JOIN projects pr ON pr.slug = c.project_slug
            WHERE ($1 = 'all' OR c.project_slug = $1)
              AND ($3 = '' OR pr.category = $3)
              AND c.content ILIKE ANY($2::text[])
            ORDER BY c.id DESC
            LIMIT $4
            """,
            clean_proj,
            patterns,
            clean_cat,
            top_k,
        )
        return [dict(r) for r in rows]

    async def count_papers(self, project_slug: str) -> int:
        pool = self._require_pool()
        val = await pool.fetchval("SELECT COUNT(*) FROM papers WHERE project_slug = $1", project_slug)
        return int(val or 0)

    # ------------------------------------------------------------------
    # Dataset Registry (Kaggle, PC, Mac, Oracle)
    # ------------------------------------------------------------------

    async def upsert_dataset(
        self,
        slug: str,
        project_slug: str,
        name: str,
        location: str = "kaggle",
        kaggle_ref: str = "",
        mount_path: str = "",
        fmt: str = "csv",
        num_samples: int = 0,
        num_classes: int = 0,
        size_mb: float = 0.0,
        description: str = "",
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        clean_slug = slug.strip().lower().replace(" ", "_")
        clean_loc = (location or "kaggle").strip().lower()
        resolved_mount = mount_path
        if not resolved_mount and clean_loc == "kaggle":
            folder = kaggle_ref.partition("/")[2] if "/" in kaggle_ref else clean_slug
            resolved_mount = f"/kaggle/input/{folder}"

        row = await pool.fetchrow(
            """
            INSERT INTO datasets (
                slug, project_slug, name, location, kaggle_ref, mount_path,
                format, num_samples, num_classes, size_mb, description
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            ON CONFLICT (slug) DO UPDATE
            SET project_slug = EXCLUDED.project_slug,
                name = EXCLUDED.name,
                location = EXCLUDED.location,
                kaggle_ref = EXCLUDED.kaggle_ref,
                mount_path = EXCLUDED.mount_path,
                format = EXCLUDED.format,
                num_samples = EXCLUDED.num_samples,
                num_classes = EXCLUDED.num_classes,
                size_mb = EXCLUDED.size_mb,
                description = EXCLUDED.description
            RETURNING id, slug, project_slug, name, location, kaggle_ref, mount_path,
                      format, num_samples, num_classes, size_mb, description, created_at
            """,
            clean_slug,
            proj["slug"],
            name,
            clean_loc,
            kaggle_ref,
            resolved_mount,
            fmt,
            num_samples,
            num_classes,
            size_mb,
            description,
        )
        return dict(row)

    async def get_dataset(self, slug: str) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            SELECT id, slug, project_slug, name, location, kaggle_ref, mount_path,
                   format, num_samples, num_classes, size_mb, description, created_at
            FROM datasets
            WHERE slug = $1
            """,
            slug.strip().lower(),
        )
        return dict(row) if row else None

    async def list_datasets(self, project_slug: str = "", location: str = "") -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            """
            SELECT id, slug, project_slug, name, location, kaggle_ref, mount_path,
                   format, num_samples, num_classes, size_mb, description, created_at
            FROM datasets
            WHERE ($1 = '' OR $1 = 'all' OR project_slug = $1)
              AND ($2 = '' OR location = $2)
            ORDER BY created_at DESC
            """,
            project_slug.strip().lower(),
            location.strip().lower(),
        )
        return [dict(r) for r in rows]

    async def delete_dataset(self, slug: str) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM datasets WHERE slug = $1", slug.strip().lower())
        return res.endswith("1")

    async def get_overview_counts(self) -> dict[str, int]:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            SELECT
                (SELECT COUNT(*) FROM projects) AS projects,
                (SELECT COUNT(*) FROM papers) AS papers,
                (SELECT COUNT(*) FROM code_references) AS refs,
                (SELECT COUNT(*) FROM notes) AS notes,
                (SELECT COUNT(*) FROM datasets) AS datasets
            """
        )
        return {k: int(v or 0) for k, v in dict(row).items()} if row else {
            "projects": 0, "papers": 0, "refs": 0, "notes": 0, "datasets": 0
        }

    # ------------------------------------------------------------------
    # Compute Nodes
    # ------------------------------------------------------------------

    async def upsert_node(
        self,
        name: str,
        kind: str,
        status: str = "online",
        capabilities: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            INSERT INTO nodes (name, kind, status, capabilities, last_seen)
            VALUES ($1, $2, $3, $4::jsonb, NOW())
            ON CONFLICT (name) DO UPDATE
            SET kind = EXCLUDED.kind,
                status = EXCLUDED.status,
                capabilities = EXCLUDED.capabilities,
                last_seen = NOW()
            RETURNING name, kind, status, capabilities, last_seen
            """,
            name,
            kind,
            status,
            json.dumps(capabilities or {}),
        )
        item = dict(row)
        item["capabilities"] = _decode_json(item["capabilities"])
        return item

    async def list_nodes(self) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch("SELECT name, kind, status, capabilities, last_seen FROM nodes ORDER BY name")
        now = datetime.now(timezone.utc)
        result = []
        for r in rows:
            item = dict(r)
            item["capabilities"] = _decode_json(item["capabilities"])
            last_seen = item.get("last_seen")
            if isinstance(last_seen, datetime):
                age_sec = (now - last_seen).total_seconds()
                if age_sec > 180:
                    item["status"] = "offline"
            result.append(item)
        return result

    # ------------------------------------------------------------------
    # Experiments & Distributed Job Queue
    # ------------------------------------------------------------------

    async def create_experiment(
        self,
        project_slug: str,
        name: str,
        target_node: str,
        script: str = "",
        config: dict[str, Any] | None = None,
        dataset_slug: str = "",
        kaggle_datasets: list[str] | None = None,
        created_by: str = "ai",
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        exp_id = f"exp-{uuid.uuid4().hex[:8]}"
        row = await pool.fetchrow(
            """
            INSERT INTO experiments (
                id, project_slug, name, target_node, status,
                dataset_slug, kaggle_datasets, script, config, created_by
            )
            VALUES ($1, $2, $3, $4, 'queued', $5, $6, $7, $8::jsonb, $9)
            RETURNING id, project_slug, name, target_node, status, dataset_slug,
                      kaggle_datasets, script, config, metrics, created_by, created_at
            """,
            exp_id,
            proj["slug"],
            name,
            target_node,
            dataset_slug,
            kaggle_datasets or [],
            script,
            json.dumps(config or {}),
            created_by,
        )
        item = dict(row)
        item["config"] = _decode_json(item["config"])
        item["metrics"] = _decode_json(item["metrics"])
        return item

    async def claim_experiment(self, node_name: str) -> dict[str, Any] | None:
        """Atomically claim the oldest queued job assigned to a compute node."""
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT id, project_slug, name, target_node, dataset_slug, kaggle_datasets, script, config
                    FROM experiments
                    WHERE target_node = $1 AND status = 'queued'
                    ORDER BY created_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """,
                    node_name,
                )
                if not row:
                    return None
                updated = await conn.fetchrow(
                    """
                    UPDATE experiments
                    SET status = 'running', started_at = NOW()
                    WHERE id = $1
                    RETURNING id, project_slug, name, target_node, status,
                              dataset_slug, kaggle_datasets, script, config, started_at
                    """,
                    row["id"],
                )
                item = dict(updated)
                item["config"] = _decode_json(item["config"])
                return item

    async def get_experiment(self, exp_id: str) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            SELECT id, project_slug, name, target_node, status, dataset_slug, kaggle_datasets,
                   script, config, metrics, logs, artifact_url, created_by,
                   created_at, started_at, finished_at
            FROM experiments
            WHERE id = $1
            """,
            exp_id,
        )
        if not row:
            return None
        item = dict(row)
        item["config"] = _decode_json(item["config"])
        item["metrics"] = _decode_json(item["metrics"])
        return item

    async def complete_experiment(
        self,
        exp_id: str,
        status: str = "completed",
        metrics: dict[str, Any] | None = None,
        logs: str = "",
        artifact_url: str = "",
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE experiments
            SET status = $2,
                metrics = $3::jsonb,
                logs = $4,
                artifact_url = $5,
                finished_at = NOW()
            WHERE id = $1
            RETURNING id, project_slug, name, target_node, status, dataset_slug,
                      kaggle_datasets, metrics, artifact_url, finished_at
            """,
            exp_id,
            status,
            json.dumps(metrics or {}),
            logs[-20000:],
            artifact_url,
        )
        if not row:
            return None
        item = dict(row)
        item["metrics"] = _decode_json(item["metrics"])
        return item

    async def list_experiments(self, project_slug: str, limit: int = 20) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            """
            SELECT id, project_slug, name, target_node, status, dataset_slug,
                   kaggle_datasets, config, metrics, artifact_url, created_by,
                   created_at, finished_at
            FROM experiments
            WHERE ($1 = 'all' OR project_slug = $1)
            ORDER BY created_at DESC
            LIMIT $2
            """,
            project_slug,
            limit,
        )
        items = []
        for r in rows:
            item = dict(r)
            item["config"] = _decode_json(item["config"])
            item["metrics"] = _decode_json(item["metrics"])
            items.append(item)
        return items

    async def record_experiment(
        self,
        project_slug: str,
        name: str,
        target_node: str = "kaggle",
        dataset_slug: str = "",
        metrics: dict[str, Any] | None = None,
        status: str = "completed",
        artifact_url: str = "",
        created_by: str = "console",
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        exp_id = f"exp-{uuid.uuid4().hex[:8]}"
        row = await pool.fetchrow(
            """
            INSERT INTO experiments (
                id, project_slug, name, target_node, status,
                dataset_slug, metrics, artifact_url, created_by, finished_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9, NOW())
            RETURNING id, project_slug, name, target_node, status, dataset_slug,
                      kaggle_datasets, config, metrics, artifact_url, created_by,
                      created_at, finished_at
            """,
            exp_id,
            proj["slug"],
            name.strip(),
            target_node.strip() or "kaggle",
            status.strip().lower() or "completed",
            dataset_slug.strip(),
            json.dumps(metrics or {}),
            artifact_url.strip(),
            created_by,
        )
        item = dict(row)
        item["config"] = _decode_json(item["config"])
        item["metrics"] = _decode_json(item["metrics"])
        return item

    async def delete_experiment(self, exp_id: str) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM experiments WHERE id = $1", exp_id.strip())
        return res.endswith("1")

    # ------------------------------------------------------------------
    # Manuscripts & LaTeX Drafts
    # ------------------------------------------------------------------

    async def list_manuscripts(self, project_slug: str = "all") -> list[dict[str, Any]]:
        pool = self._require_pool()
        clean = (project_slug or "all").strip().lower()
        rows = await pool.fetch(
            """
            SELECT m.id, m.project_slug, m.title, m.venue, m.template, m.status, m.round,
                   m.deadline, m.authors, m.repo_ref, m.created_at, m.updated_at,
                   (SELECT COUNT(*) FROM review_comments r WHERE r.manuscript_id = m.id) AS total_reviews,
                   (SELECT COUNT(*) FROM review_comments r WHERE r.manuscript_id = m.id AND r.status <> 'addressed') AS open_reviews
            FROM manuscripts m
            WHERE ($1 = 'all' OR m.project_slug = $1)
            ORDER BY m.updated_at DESC, m.id DESC
            """,
            clean,
        )
        return [dict(r) for r in rows]

    async def get_manuscript(self, manuscript_id: int) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            SELECT m.id, m.project_slug, m.title, m.venue, m.template, m.status, m.round,
                   m.deadline, m.authors, m.repo_ref, m.tex_source, m.bibtex_source,
                   m.created_at, m.updated_at,
                   (SELECT COUNT(*) FROM review_comments r WHERE r.manuscript_id = m.id) AS total_reviews,
                   (SELECT COUNT(*) FROM review_comments r WHERE r.manuscript_id = m.id AND r.status <> 'addressed') AS open_reviews
            FROM manuscripts m
            WHERE m.id = $1
            """,
            manuscript_id,
        )
        return dict(row) if row else None

    async def create_manuscript(
        self,
        project_slug: str,
        title: str,
        *,
        venue: str = "",
        template: str = "ieee",
        status: str = "drafting",
        round_name: str = "R0",
        deadline: str = "",
        authors: str = "",
        repo_ref: str = "",
        tex_source: str = "",
        bibtex_source: str = "",
    ) -> dict[str, Any]:
        proj = await self.ensure_project(project_slug)
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            INSERT INTO manuscripts (
                project_slug, title, venue, template, status, round,
                deadline, authors, repo_ref, tex_source, bibtex_source
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            RETURNING id, project_slug, title, venue, template, status, round,
                      deadline, authors, repo_ref, tex_source, bibtex_source,
                      created_at, updated_at
            """,
            proj["slug"],
            title.strip(),
            venue.strip(),
            (template or "ieee").strip().lower(),
            (status or "drafting").strip().lower(),
            (round_name or "R0").strip(),
            deadline.strip(),
            authors.strip(),
            repo_ref.strip(),
            tex_source,
            bibtex_source,
        )
        item = dict(row)
        item["total_reviews"] = 0
        item["open_reviews"] = 0
        return item

    async def update_manuscript(
        self,
        manuscript_id: int,
        *,
        title: str | None = None,
        venue: str | None = None,
        template: str | None = None,
        status: str | None = None,
        round_name: str | None = None,
        deadline: str | None = None,
        authors: str | None = None,
        repo_ref: str | None = None,
        tex_source: str | None = None,
        bibtex_source: str | None = None,
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE manuscripts
            SET title = COALESCE($2, title),
                venue = COALESCE($3, venue),
                template = COALESCE($4, template),
                status = COALESCE($5, status),
                round = COALESCE($6, round),
                deadline = COALESCE($7, deadline),
                authors = COALESCE($8, authors),
                repo_ref = COALESCE($9, repo_ref),
                tex_source = COALESCE($10, tex_source),
                bibtex_source = COALESCE($11, bibtex_source),
                updated_at = NOW()
            WHERE id = $1
            RETURNING id, project_slug, title, venue, template, status, round,
                      deadline, authors, repo_ref, tex_source, bibtex_source,
                      created_at, updated_at
            """,
            manuscript_id,
            title,
            venue,
            template,
            status,
            round_name,
            deadline,
            authors,
            repo_ref,
            tex_source,
            bibtex_source,
        )
        return dict(row) if row else None

    async def delete_manuscript(self, manuscript_id: int) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM manuscripts WHERE id = $1", manuscript_id)
        return res.endswith("1")

    # ------------------------------------------------------------------
    # Peer-Review Comments & Rebuttal Tracking
    # ------------------------------------------------------------------

    async def list_review_comments(
        self,
        manuscript_id: int,
        status: str = "",
        reviewer: str = "",
    ) -> list[dict[str, Any]]:
        pool = self._require_pool()
        rows = await pool.fetch(
            """
            SELECT id, manuscript_id, project_slug, round, reviewer, category,
                   severity, status, comment, response, changes_made, evidence_ref,
                   created_at, updated_at
            FROM review_comments
            WHERE manuscript_id = $1
              AND ($2 = '' OR status = $2)
              AND ($3 = '' OR reviewer = $3)
            ORDER BY reviewer ASC, id ASC
            """,
            manuscript_id,
            status.strip().lower(),
            reviewer.strip(),
        )
        return [dict(r) for r in rows]

    async def create_review_comment(
        self,
        manuscript_id: int,
        project_slug: str,
        comment: str,
        *,
        round_name: str = "R1",
        reviewer: str = "Reviewer 1",
        category: str = "other",
        severity: str = "major",
        status: str = "open",
        response: str = "",
        changes_made: str = "",
        evidence_ref: str = "",
    ) -> dict[str, Any]:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            INSERT INTO review_comments (
                manuscript_id, project_slug, round, reviewer, category,
                severity, status, comment, response, changes_made, evidence_ref
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            RETURNING id, manuscript_id, project_slug, round, reviewer, category,
                      severity, status, comment, response, changes_made, evidence_ref,
                      created_at, updated_at
            """,
            manuscript_id,
            project_slug,
            (round_name or "R1").strip(),
            (reviewer or "Reviewer 1").strip(),
            (category or "other").strip().lower(),
            (severity or "major").strip().lower(),
            (status or "open").strip().lower(),
            comment.strip(),
            response.strip(),
            changes_made.strip(),
            evidence_ref.strip(),
        )
        return dict(row)

    async def update_review_comment(
        self,
        comment_id: int,
        *,
        round_name: str | None = None,
        reviewer: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        comment: str | None = None,
        response: str | None = None,
        changes_made: str | None = None,
        evidence_ref: str | None = None,
    ) -> dict[str, Any] | None:
        pool = self._require_pool()
        row = await pool.fetchrow(
            """
            UPDATE review_comments
            SET round = COALESCE($2, round),
                reviewer = COALESCE($3, reviewer),
                category = COALESCE($4, category),
                severity = COALESCE($5, severity),
                status = COALESCE($6, status),
                comment = COALESCE($7, comment),
                response = COALESCE($8, response),
                changes_made = COALESCE($9, changes_made),
                evidence_ref = COALESCE($10, evidence_ref),
                updated_at = NOW()
            WHERE id = $1
            RETURNING id, manuscript_id, project_slug, round, reviewer, category,
                      severity, status, comment, response, changes_made, evidence_ref,
                      created_at, updated_at
            """,
            comment_id,
            round_name,
            reviewer,
            category,
            severity,
            status,
            comment,
            response,
            changes_made,
            evidence_ref,
        )
        return dict(row) if row else None

    async def delete_review_comment(self, comment_id: int) -> bool:
        pool = self._require_pool()
        res = await pool.execute("DELETE FROM review_comments WHERE id = $1", comment_id)
        return res.endswith("1")


db = Database()
