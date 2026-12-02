import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from hub.compute.contracts import Job, State
from pc.provider import LocalProvider


class PCArtifacts(unittest.IsolatedAsyncioTestCase):
    async def test_restart_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory, "work")
            work.mkdir()
            storage = Path(directory, "storage")
            (work / "demo.py").write_text(
                "import os, pathlib\n"
                "pathlib.Path(os.environ['EXP_METRICS']).write_text('{\\\"score\\\":42}')\n"
                "pathlib.Path('result.txt').write_text('verified')\n",
                encoding="utf-8",
            )
            job = Job("qa-artifact", "qa", "local", "revision", "demo.py")
            scripts = {("qa", "local", "revision", "demo.py"): "demo.py"}
            provider = LocalProvider(str(work), scripts, artifact_root=storage)
            await provider.submit(job)
            await provider.tasks[job.id]
            self.assertEqual((await provider.status(job.id)).state, State.COMPLETED)
            restarted = LocalProvider(str(work), scripts, artifact_root=storage)
            result = await restarted.collect(job.id)
            self.assertEqual(result.metrics, {"score":42})
            digest, = result.artifacts
            payload = (storage / digest).read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), digest)
            files = {entry["path"]: entry for entry in json.loads(payload)["files"]}
            self.assertEqual((storage / files["result.txt"]["object"]).read_text(), "verified")
