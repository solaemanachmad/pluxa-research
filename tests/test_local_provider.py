import asyncio
import tempfile
import unittest
from pathlib import Path

from hub.compute.contracts import Job, State
from pc.provider import LocalProvider


class LocalProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_execution(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.py").write_text(
                "import os, json\n"
                "from pathlib import Path\n"
                "Path(os.environ['EXP_METRICS']).write_text(json.dumps({'score': 42}))\n",
                encoding="utf-8",
            )
            job = Job("test", "qa", "local", "revision", "demo.py")
            provider = LocalProvider(root, {("qa", "local", "revision", "demo.py"): "demo.py"}, timeout=10)
            run = await provider.submit(job)
            self.assertEqual(await provider.submit(job), run)
            await asyncio.wait_for(provider.tasks[job.id], 15)
            self.assertEqual((await provider.status(job.id)).state, State.COMPLETED)
            self.assertEqual((await provider.collect(job.id)).metrics, {"score": 42})

    async def test_unregistered_script(self):
        with tempfile.TemporaryDirectory() as root:
            provider = LocalProvider(root, {})
            with self.assertRaises(ValueError):
                await provider.submit(Job("test", "qa", "local", "revision", "unknown.py"))
