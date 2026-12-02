import unittest
from dataclasses import asdict
from unittest.mock import AsyncMock

from hub.compute.contracts import Job, Registry
from hub.compute.engine import Engine
from hub.compute.mock import MockProvider


class TestEngine(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_collect(self):
        job = Job("job-1", "demo", "synthetic", "revision", "demo.py")
        row = {"id": job.id, "fence": 1, "specification": asdict(job)}
        queue = AsyncMock()
        queue.claim.return_value = row
        queue.renew.return_value = True
        queue.transition.return_value = True
        registry = Registry()
        provider = MockProvider()
        registry.register(provider)
        engine = Engine(queue, registry, "test")
        self.assertTrue(await engine.dispatch())
        await provider.finish(job.id)
        self.assertTrue(await engine.poll({**row, "provider": "mock", "execution": job.id}))
        queue.transition.assert_awaited_with(
            job.id, "test", 1, "collecting", "completed",
            result={"metrics": {"synthetic": 1.0}, "artifacts": ()},
        )

    async def test_no_capacity(self):
        queue = AsyncMock()
        job = Job("job-1", "demo", "synthetic", "revision", "demo.py")
        queue.claim.return_value = {"id": job.id, "fence": 1, "specification": asdict(job)}
        engine = Engine(queue, Registry(), "test")
        self.assertFalse(await engine.dispatch())
        queue.transition.assert_awaited_once_with(job.id, "test", 1, "dispatching", "queued")
