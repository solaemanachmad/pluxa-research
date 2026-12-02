import asyncio
import unittest
from unittest.mock import AsyncMock

from hub.compute.worker import Worker


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_tick(self):
        engine = AsyncMock()
        engine.owner = "worker"
        engine.queue.owned.return_value = [{"id": "a"}, {"id": "b"}]
        await Worker(engine).tick()
        engine.queue.recover.assert_awaited_once()
        engine.queue.owned.assert_awaited_once_with("worker")
        self.assertEqual(engine.poll.await_count, 2)
        engine.dispatch.assert_awaited_once()

    async def test_poll_failure_does_not_block_dispatch(self):
        engine = AsyncMock()
        engine.queue.owned.return_value = [{"id": "a"}]
        engine.poll.side_effect = RuntimeError("synthetic provider failure")
        with self.assertLogs("hub.compute.worker", level="ERROR"):
            await Worker(engine).tick()
        engine.dispatch.assert_awaited_once()

    async def test_stop(self):
        engine = AsyncMock()
        stop = asyncio.Event()
        stop.set()
        await Worker(engine).run(stop)
        engine.queue.recover.assert_not_awaited()
