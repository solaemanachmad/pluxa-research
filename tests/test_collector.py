import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from hub.compute.collector import Collector
from hub.compute.contracts import Job


class CollectorTests(unittest.TestCase):
    def test_collection(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root, "output")
            source.mkdir()
            storage = Path(root, "objects")
            (source / "metrics.json").write_bytes(b"{}")
            collector = Collector(storage)
            job = Job("qa", "research", "local", "revision", "demo.py")
            digest = collector.collect(job, "pc", "run", source)
            payload = (storage / digest).read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), digest)
            record = json.loads(payload)
            self.assertEqual((storage / record["files"][0]["object"]).read_bytes(), b"{}")
            self.assertEqual(collector.collect(job, "pc", "run", source), digest)

    def test_overlapping_storage(self):
        with tempfile.TemporaryDirectory() as root:
            collector = Collector(Path(root, "objects"))
            job = Job("qa", "research", "local", "revision", "demo.py")
            with self.assertRaises(ValueError):
                collector.collect(job, "pc", "run", root)
