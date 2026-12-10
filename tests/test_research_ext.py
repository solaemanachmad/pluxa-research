"""Unit tests for Pluxa Research extension mode, SSRF guard, OpenAlex/arXiv helpers, and BibTeX."""

from __future__ import annotations

import asyncio
import unittest

from hub.server import RESEARCH_EXTENSION_PLUGINS, build_mcp, resolve_plugin_names
from hub.services.net import validate_public_url
from hub.services.papers import (
    deduplicate_papers,
    format_bibtex,
    normalize_arxiv_id,
    reconstruct_openalex_abstract,
)


class TestResearchExtension(unittest.TestCase):
    def test_resolve_plugin_names_modes(self):
        all_mods = [
            "agent",
            "ai",
            "dataset",
            "exp",
            "kaggle",
            "memory",
            "notify",
            "prompts",
            "research",
            "web",
            "writer",
        ]
        research_only = resolve_plugin_names(all_mods, extension_mode="research")
        self.assertEqual(research_only, sorted(RESEARCH_EXTENSION_PLUGINS))
        self.assertNotIn("kaggle", research_only)
        self.assertNotIn("exp", research_only)

        full = resolve_plugin_names(all_mods, extension_mode="full")
        self.assertEqual(full, all_mods)

        custom = resolve_plugin_names(all_mods, extension_mode="full", enabled_plugins="research, web")
        self.assertEqual(custom, ["research", "web"])

    def test_validate_public_url_blocks_ssrf(self):
        for bad in (
            "http://127.0.0.1:8080/secret",
            "http://localhost/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/internal",
            "http://192.168.1.1/",
            "http://[::1]/",
            "http://hub.internal/mcp",
            "file:///etc/passwd",
        ):
            with self.assertRaises(ValueError, msg=f"Expected rejection for {bad}"):
                validate_public_url(bad, resolve_dns=False)

        self.assertEqual(
            validate_public_url("https://arxiv.org/pdf/2401.12345.pdf", resolve_dns=False),
            "https://arxiv.org/pdf/2401.12345.pdf",
        )

    def test_openalex_abstract_and_arxiv_normalization(self):
        inv = {"Neural": [0], "scaling": [1], "laws": [2], "work.": [3]}
        self.assertEqual(reconstruct_openalex_abstract(inv), "Neural scaling laws work.")
        self.assertEqual(reconstruct_openalex_abstract(None), "")

        self.assertEqual(normalize_arxiv_id("https://arxiv.org/abs/2401.12345v2"), "2401.12345v2")
        self.assertEqual(normalize_arxiv_id("https://arxiv.org/pdf/2401.12345.pdf"), "2401.12345")
        self.assertEqual(normalize_arxiv_id("arXiv:2305.00001"), "2305.00001")

    def test_deduplicate_papers_and_bibtex(self):
        deduped = deduplicate_papers(
            [
                {"title": "Attention Is All You Need", "doi": "10.48550/arXiv.1706.03762", "arxiv_id": "1706.03762"},
                {"title": "Attention Is All You Need!", "doi": "10.48550/arxiv.1706.03762", "arxiv_id": ""},
                {"title": "TimesNet", "doi": "", "arxiv_id": "2210.02186"},
            ]
        )
        self.assertEqual(len(deduped), 2)

        bib = format_bibtex(
            title="Attention Is All You Need",
            authors="Ashish Vaswani, Noam Shazeer",
            year=2017,
            venue="NeurIPS",
            doi="10.48550/arXiv.1706.03762",
            arxiv_id="1706.03762",
        )
        self.assertIn("@article{vaswani2017attention,", bib)
        self.assertIn("Ashish Vaswani and Noam Shazeer", bib)
        self.assertIn("journal = {NeurIPS}", bib)
        self.assertIn("eprint = {1706.03762}", bib)

    def test_research_mode_registers_concise_single_word_tools(self):
        mcp_instance = build_mcp()
        tools = asyncio.run(mcp_instance.list_tools())
        names = sorted(t.name for t in tools)
        expected = [
            "backup",
            "cite",
            "datasets",
            "docs",
            "draft",
            "fetch",
            "find",
            "ingest",
            "kb",
            "notes",
            "papers",
            "refs",
            "reviews",
            "write",
        ]
        self.assertEqual(names, expected)
        self.assertTrue(all("_" not in name for name in names))


if __name__ == "__main__":
    unittest.main()
