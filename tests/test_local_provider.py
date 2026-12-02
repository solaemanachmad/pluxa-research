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

    async def test_restart_preserves_completed_execution(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "demo.py").write_text("print('synthetic')", encoding="utf-8")
            scripts = {("qa", "local", "revision", "demo.py"): "demo.py"}
            job = Job("restart-test", "qa", "local", "revision", "demo.py")
            first = LocalProvider(root, scripts)
            await first.submit(job)
            await asyncio.wait_for(first.tasks[job.id], 15)
            second = LocalProvider(root, scripts)
            self.assertEqual((await second.submit(job)).state, State.COMPLETED)
            self.assertEqual(second.tasks, {})

    async def test_interrupted_execution_blocks_replay(self):
        from pc.journal import Journal
        from dataclasses import asdict
        import json
        with tempfile.TemporaryDirectory() as root:
            job = Job("interrupted", "qa", "local", "revision", "demo.py")
            journal = Journal(Path(root, "compute.sqlite3"))
            journal.reserve(job.id, json.dumps(asdict(job), sort_keys=True, allow_nan=False))
            provider = LocalProvider(root, {})
            self.assertEqual((await provider.resources()).available, 0)
            self.assertEqual((await provider.submit(job)).state, State.RUNNING)
            self.assertEqual(provider.tasks, {})
