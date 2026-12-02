"""Integration tests against an explicitly provisioned disposable PostgreSQL database."""
import asyncio
import os
import unittest
from pathlib import Path

from hub.compute.contracts import Job, Registry
from hub.compute.engine import Engine
from hub.compute.mock import MockProvider
from hub.compute.queue import Queue


@unittest.skipUnless(os.getenv("PLUXA_TEST_DATABASE"), "Disposable test database required")
class TestQueue(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import asyncpg
        self.pool = await asyncpg.create_pool(os.environ["PLUXA_TEST_DATABASE"])
        async with self.pool.acquire() as conn:
            await conn.execute(Path("infra/migrations/001_compute.sql").read_text())
        self.queue = Queue(self.pool)
        import uuid
        self.id = str(uuid.uuid4())

    async def asyncTearDown(self):
        await self.pool.close()

    async def enqueue(self):
        await self.queue.create(Job(self.id, "qa", "synthetic", "revision", "demo.py"))
        self.assertFalse(await self.queue.approve(self.id, "wrong-project"))
        self.assertTrue(await self.queue.approve(self.id, "qa"))

    async def test_claim_and_fence(self):
        await self.enqueue()
        claims = await asyncio.gather(self.queue.claim("a"), self.queue.claim("b"))
        rows = [row for row in claims if row is not None]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["id"], self.id)
        self.assertFalse(await self.queue.renew(self.id, "wrong", row["fence"]))
        self.assertFalse(await self.queue.renew(self.id, row["lease_owner"], row["fence"] + 1))
        self.assertTrue(await self.queue.transition(self.id, row["lease_owner"], row["fence"], "dispatching", "reconcile"))

    async def test_engine_lifecycle(self):
        await self.enqueue()
        registry = Registry()
        provider = MockProvider()
        registry.register(provider)
        engine = Engine(self.queue, registry, "qa")
        self.assertTrue(await engine.dispatch())
        async with self.pool.acquire() as conn:
            row = dict(await conn.fetchrow("SELECT * FROM compute_jobs WHERE id=$1", self.id))
        await provider.finish(self.id)
        self.assertTrue(await engine.poll(row))
        async with self.pool.acquire() as conn:
            self.assertEqual(await conn.fetchval("SELECT state FROM compute_jobs WHERE id=$1", self.id), "completed")
