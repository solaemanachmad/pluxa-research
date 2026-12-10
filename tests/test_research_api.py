"""Unit tests for the /api/research/* REST management API and public status page."""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from hub.config import get_settings
from hub.main import create_app


class TestResearchApi(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = TestClient(self.app)
        self.token = get_settings().hub_token
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def test_public_health_and_status_page(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "pluxa-research")
        self.assertEqual(body["version"], "0.5.0")

        root = self.client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertIn("Pluxa Research", root.text)
        self.assertIn("Open in Pluxa Console", root.text)

        dash = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(dash.status_code, 302)
        self.assertEqual(dash.headers["location"], "/")

    def test_research_api_requires_bearer_token(self):
        res = self.client.get("/api/research/overview")
        self.assertEqual(res.status_code, 401)

    def test_overview_and_projects_crud(self):
        fake_projects = [
            {
                "slug": "general",
                "name": "General Workspace",
                "category": "research",
                "status": "active",
                "description": "",
                "tags": [],
                "paper_count": 2,
                "dataset_count": 1,
                "note_count": 3,
                "ref_count": 4,
                "exp_count": 0,
            }
        ]
        fake_counts = {"projects": 1, "papers": 2, "refs": 4, "notes": 3, "datasets": 1}
        with (
            patch("hub.research_api.db.list_projects", new=AsyncMock(return_value=fake_projects)),
            patch("hub.research_api.db.get_overview_counts", new=AsyncMock(return_value=fake_counts)),
            patch("hub.research_api.db.ensure_project", new=AsyncMock(return_value={"slug": "vision", "name": "Vision"})),
        ):
            ov = self.client.get("/api/research/overview", headers=self.headers)
            self.assertEqual(ov.status_code, 200)
            self.assertEqual(ov.json()["counts"]["papers"], 2)

            created = self.client.post(
                "/api/research/projects",
                headers=self.headers,
                json={"slug": "vision", "name": "Vision", "category": "ml"},
            )
            self.assertEqual(created.status_code, 200)
            self.assertEqual(created.json()["project"]["slug"], "vision")

        del_general = self.client.delete("/api/research/projects/general", headers=self.headers)
        self.assertEqual(del_general.status_code, 400)

    def test_papers_notes_refs_and_writer(self):
        with (
            patch("hub.research_api.db.list_papers", new=AsyncMock(return_value=[{"id": 1, "title": "TimesNet"}])),
            patch("hub.research_api.db.save_note", new=AsyncMock(return_value={"id": 7, "title": "Plan", "content": "Run eval"})),
            patch("hub.research_api.db.save_code_ref", new=AsyncMock(return_value={"id": 3, "title": "Repo", "repo_or_url": "owner/repo"})),
            patch("hub.research_api.writer_svc.build_paper_matrix", new=AsyncMock(return_value={"project": "all", "count": 1, "format": "markdown", "table": "| ID | Paper |"})),
        ):
            papers = self.client.get("/api/research/papers?project=all", headers=self.headers)
            self.assertEqual(papers.status_code, 200)
            self.assertEqual(papers.json()["count"], 1)

            note = self.client.post(
                "/api/research/notes",
                headers=self.headers,
                json={"project": "general", "title": "Plan", "content": "Run eval"},
            )
            self.assertEqual(note.status_code, 200)
            self.assertEqual(note.json()["note"]["id"], 7)

            ref = self.client.post(
                "/api/research/refs",
                headers=self.headers,
                json={"project": "general", "title": "Repo", "repo_or_url": "owner/repo", "kind": "github"},
            )
            self.assertEqual(ref.status_code, 200)
            self.assertEqual(ref.json()["reference"]["id"], 3)

            written = self.client.post(
                "/api/research/write",
                headers=self.headers,
                json={"kind": "matrix", "project": "all", "fmt": "markdown"},
            )
            self.assertEqual(written.status_code, 200)
            self.assertIn("| ID |", written.json()["content"])

    def test_search_manuscript_and_latex_check(self):
        with (
            patch(
                "hub.research_api.paper_svc.search_papers",
                new=AsyncMock(return_value={"query": "llm", "count": 1, "papers": [{"title": "Paper A"}], "warnings": []}),
            ) as mock_search,
            patch(
                "hub.research_api.writer_svc.build_latex_manuscript",
                new=AsyncMock(return_value={"project": "general", "template": "ieee", "tex": "\\documentclass{IEEEtran}", "bibtex": "", "lint": {"valid": True, "issues": []}}),
            ) as mock_ms,
        ):
            sr = self.client.post(
                "/api/research/papers/search",
                headers=self.headers,
                json={"query": "llm", "source": "semantic", "limit": 5},
            )
            self.assertEqual(sr.status_code, 200)
            self.assertEqual(sr.json()["results"][0]["title"], "Paper A")
            mock_search.assert_awaited_once_with(query="llm", limit=5, source="semantic_scholar")

            ms = self.client.post(
                "/api/research/write",
                headers=self.headers,
                json={"kind": "manuscript", "project": "all", "template": "ieee"},
            )
            self.assertEqual(ms.status_code, 200)
            self.assertIn("IEEEtran", ms.json()["content"])
            self.assertEqual(mock_ms.await_args.kwargs["project"], "general")

        chk = self.client.post(
            "/api/research/write",
            headers=self.headers,
            json={"kind": "check", "tex_source": "\\begin{document}"},
        )
        self.assertEqual(chk.status_code, 200)
        self.assertFalse(chk.json()["valid"])
        self.assertGreater(len(chk.json()["issues"]), 0)

    def test_papers_include_cite_key(self):
        fake_papers = [
            {"id": 1, "title": "Attention Is All You Need", "authors": "Ashish Vaswani, Noam Shazeer", "year": 2017},
            {"id": 2, "title": "TimesNet", "authors": "", "year": 2023},
        ]
        with patch("hub.research_api.db.list_papers", new=AsyncMock(return_value=fake_papers)):
            res = self.client.get("/api/research/papers?project=general", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        papers = res.json()["papers"]
        self.assertEqual(len(papers), 2)
        self.assertEqual(papers[0]["cite_key"], "ashishvaswani2017attention")
        self.assertTrue(papers[1]["cite_key"])

    def test_ingest_pdf_deduplicates_existing_paper(self):
        import asyncio
        from types import SimpleNamespace
        from hub.services import rag as rag_svc

        existing = {
            "id": 42,
            "project_slug": "general",
            "title": "Existing Paper",
            "storage_key": "papers/general/42.pdf",
            "chunk_count": 12,
            "summary": "Already summarized.",
        }
        update_review = AsyncMock(return_value=existing)
        fake_repo = SimpleNamespace(
            find_duplicate_paper=AsyncMock(return_value=existing),
            update_paper_review=update_review,
        )
        res = asyncio.run(
            rag_svc.ingest_pdf(
                pdf_url_or_key="https://arxiv.org/pdf/1706.03762.pdf",
                title="Existing Paper",
                project="general",
                doi="10.48550/arXiv.1706.03762",
                method="Transformer",
                database=fake_repo,
            )
        )
        self.assertTrue(res["already_exists"])
        self.assertEqual(res["paper_id"], 42)
        self.assertEqual(res["processed_by"], "deduplicated")
        self.assertEqual(res["chunks_stored"], 12)
        update_review.assert_awaited_once()

    def test_ai_client_prefers_pluxa_core_gateway(self):
        import asyncio
        from types import SimpleNamespace
        from hub.services.ai import AIClient

        fake_cfg = SimpleNamespace(
            pluxa_ai_url="http://pluxa-hub:8080/api/ai/v1",
            pluxa_ai_token="core-secret",
            ai_api_key="",
            default_provider="qwen",
            embed_provider="gemini",
        )
        client = AIClient()
        with patch("hub.services.ai.get_settings", return_value=fake_cfg):
            self.assertTrue(client.is_configured())
            resolved_chat = asyncio.run(client._resolve_provider(for_embed=False))
            resolved_embed = asyncio.run(client._resolve_provider(for_embed=True))
        self.assertEqual(resolved_chat["name"], "pluxa-core")
        self.assertEqual(resolved_chat["base_url"], "http://pluxa-hub:8080/api/ai/v1")
        self.assertEqual(resolved_chat["model"], "auto")
        self.assertEqual(resolved_embed["name"], "pluxa-core")
        self.assertEqual(resolved_embed["model"], "auto")


if __name__ == "__main__":
    unittest.main()
