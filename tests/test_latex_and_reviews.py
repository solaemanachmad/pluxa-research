"""Unit tests for LaTeX error extraction, reviewer email parser, rebuttal generator, and manuscript/review API."""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from hub.config import get_settings
from hub.main import create_app
from hub.services.latex import build_rebuttal, extract_latex_errors, parse_reviewer_email


class TestLatexAndReviews(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = TestClient(self.app)
        self.headers = {"Authorization": f"Bearer {get_settings().hub_token}"}

    def test_extract_latex_errors(self):
        log = """
This is pdfTeX, Version 3.141592653
./main.tex:19: Missing $ inserted.
! Undefined control sequence.
l.42 \\badmacro
             {hello}
! Emergency stop.
"""
        errs = extract_latex_errors(log)
        self.assertTrue(any("Undefined control sequence" in e and "l.42" in e for e in errs))
        self.assertTrue(any("main.tex:19: Missing $ inserted." in e for e in errs))

    def test_parse_reviewer_email_and_rebuttal(self):
        raw_email = """
Dear Author,
Please submit your major revision by 2026-08-15.

Reviewer #1:
1. Please add an ablation study comparing attention heads on GazeCom.
2. Minor typo in Figure 2 caption.

Reviewer 2:
- Clarify the time complexity of the proposed algorithm and proof of convergence.
"""
        parsed = parse_reviewer_email(raw_email, default_round="R1")
        self.assertEqual(parsed["deadline"], "2026-08-15")
        self.assertEqual(len(parsed["comments"]), 3)
        self.assertEqual(parsed["comments"][0]["reviewer"], "Reviewer 1")
        self.assertEqual(parsed["comments"][0]["category"], "experiment")
        self.assertEqual(parsed["comments"][1]["severity"], "minor")
        self.assertEqual(parsed["comments"][2]["reviewer"], "Reviewer 2")
        self.assertEqual(parsed["comments"][2]["category"], "methodology")

        ms = {"id": 1, "title": "TimesNet Eye Movement", "venue": "IEEE TNNLS", "round": "R1"}
        comments = [
            {
                "reviewer": "Reviewer 1",
                "comment": "Add ablation study.",
                "response": "Added Table IV with 2, 4, and 8 heads.",
                "changes_made": "Section IV-C, Table IV",
                "evidence_ref": "commit abc1234",
                "status": "addressed",
            }
        ]
        md = build_rebuttal(ms, comments, fmt="markdown")
        self.assertIn("Response to Reviewers (R1)", md["content"])
        self.assertIn("Added Table IV", md["content"])
        self.assertEqual(md["addressed_comments"], 1)

        tex = build_rebuttal(ms, comments, fmt="latex")
        self.assertIn(r"\documentclass[11pt]{article}", tex["content"])
        self.assertIn("commit abc1234", tex["content"])

    def test_manuscript_compile_and_reviews_api(self):
        fake_ms = {
            "id": 10,
            "project_slug": "eye_movement",
            "title": "Eye Tracking Paper",
            "venue": "IEEE",
            "template": "ieee",
            "status": "major_revision",
            "round": "R1",
            "deadline": "2026-09-01",
            "authors": "A. Author",
            "repo_ref": "owner/repo",
            "tex_source": r"\documentclass{article}\begin{document}Hi\end{document}",
            "bibtex_source": "",
        }
        with (
            patch("hub.research_api.db.get_manuscript", new=AsyncMock(return_value=fake_ms)),
            patch("hub.research_api.writer_svc.export_bibtex", new=AsyncMock(return_value={"bibtex": ""})),
            patch(
                "hub.research_api.latex_svc.compile_latex",
                new=AsyncMock(return_value={"ok": True, "pdf_bytes": b"%PDF-1.4\n%ok", "size_bytes": 12, "engine": "pdflatex"}),
            ),
        ):
            resp = self.client.post("/api/research/manuscripts/10/compile", headers=self.headers, json={})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers["content-type"], "application/pdf")
            self.assertTrue(resp.content.startswith(b"%PDF-1.4"))

        with (
            patch("hub.research_api.db.get_manuscript", new=AsyncMock(return_value=fake_ms)),
            patch("hub.research_api.db.create_review_comment", new=AsyncMock(return_value={"id": 1, "reviewer": "Reviewer 1", "comment": "Add baseline"})),
            patch("hub.research_api.db.update_manuscript", new=AsyncMock(return_value=fake_ms)),
        ):
            imp = self.client.post(
                "/api/research/manuscripts/10/reviews/import",
                headers=self.headers,
                json={"raw_email": "Deadline 2026-09-10\nReviewer 1:\n1. Add baseline comparison on GazeCom dataset.", "round": "R1"},
            )
            self.assertEqual(imp.status_code, 200)
            self.assertEqual(imp.json()["imported"], 1)
            self.assertEqual(imp.json()["deadline"], "2026-09-10")


if __name__ == "__main__":
    unittest.main()
