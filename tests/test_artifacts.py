import hashlib
import tempfile
import unittest
from pathlib import Path

from hub.compute.artifacts import manifest
from hub.compute.contracts import Job


class ArtifactTests(unittest.TestCase):
    def test_manifest(self):
        job = Job("qa", "research", "local", "revision", "demo.py", config={"private": "value"})
        with tempfile.TemporaryDirectory() as root:
            Path(root, "metrics.json").write_bytes(b"{}")
            result = manifest(job, "pc", "run", root)
            self.assertEqual(result["files"][0]["sha256"], hashlib.sha256(b"{}").hexdigest())
            self.assertEqual(result["job"]["revision"], "revision")
            self.assertNotIn("config", result["job"])
            self.assertEqual(result, manifest(job, "pc", "run", root))
            with self.assertRaises(ValueError):
                manifest(job, "pc", "run", root, max_bytes=1)
