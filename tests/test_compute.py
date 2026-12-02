import asyncio
import unittest

from hub.compute.contracts import Job, Registry, State
from hub.compute.mock import MockProvider
from hub.compute.scheduler import Scheduler


class TestCompute(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.registry = Registry()
        self.cpu = MockProvider("cpu")
        self.gpu = MockProvider("gpu", accelerators=frozenset({"gpu"}))
        self.registry.register(self.cpu)
        self.registry.register(self.gpu)
        self.scheduler = Scheduler(self.registry)

    def job(self, id="job-1", accelerator="cpu"):
        return Job(id, "demo", "synthetic", "test-revision", "demo.py", accelerator)

    async def test_lifecycle(self):
        job = self.job(accelerator="gpu")
        assignment = await self.scheduler.submit(job)
        self.assertEqual(assignment.provider, "gpu")
        self.assertEqual((await self.scheduler.status(job.id)).state, State.RUNNING)
        await self.gpu.finish(job.id)
        self.assertEqual((await self.scheduler.collect(job.id)).metrics, {"synthetic": 1.0})

    async def test_capacity_and_cancel(self):
        first = self.job()
        second = self.job("job-2")
        await self.scheduler.submit(first)
        self.assertIsNone(await self.scheduler.submit(second))
        self.assertEqual((await self.scheduler.cancel(first.id)).state, State.CANCELLED)
        self.assertIsNotNone(await self.scheduler.submit(second))

    async def test_idempotency(self):
        job = self.job()
        first = await self.scheduler.submit(job)
        self.assertEqual(await self.scheduler.submit(job), first)
        with self.assertRaises(ValueError):
            await self.scheduler.submit(self.job(accelerator="gpu"))

    async def test_concurrent_capacity(self):
        assignments = await asyncio.gather(
            self.scheduler.submit(self.job("job-1")),
            self.scheduler.submit(self.job("job-2")),
        )
        self.assertEqual(sum(item is not None for item in assignments), 1)

    async def test_collect_before_completion(self):
        job = self.job()
        await self.scheduler.submit(job)
        with self.assertRaises(RuntimeError):
            await self.scheduler.collect(job.id)
