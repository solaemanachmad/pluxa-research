"""Regression tests for filesystem and process boundaries."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hub.storage import LocalStorage
from pc.runner import execute_job, resolve_script


class TestBoundaries(unittest.TestCase):
    def test_storage_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalStorage(tmp)
            for key in ("../outside", "/absolute", ".", "a/../b"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    store.save(key, b"test")

    def test_script_rejects_sibling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "work"
            root.mkdir()
            sibling = Path(tmp) / "workspace"
            sibling.mkdir()
            script = sibling / "demo.py"
            script.touch()
            with self.assertRaises(ValueError):
                resolve_script(root, str(script))

    def test_invalid_run_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                execute_job({"id": "../outside"}, tmp)

    def test_child_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "demo.py").write_text(
                "import os\nassert 'PLUXA_TEST_SECRET' not in os.environ\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"PLUXA_TEST_SECRET": "synthetic"}):
                result = execute_job({"id": "exp-test", "script": "demo.py"}, tmp)
            self.assertEqual(result["status"], "completed")
