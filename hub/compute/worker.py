"""Supervised execution loop; uncertain executions remain quarantined."""
import asyncio
import logging

from hub.compute.engine import Engine

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, engine: Engine, interval: float = 2.0):
        if interval <= 0:
            raise ValueError("Interval must be positive")
        self.engine = engine
        self.interval = interval

    async def tick(self):
        await self.engine.queue.recover()
        rows = await self.engine.queue.owned(self.engine.owner)
        async def poll(row):
            try:
                await self.engine.poll(row)
            except Exception:
                log.exception("Polling failed for job %s", row["id"])
        await asyncio.gather(*(poll(row) for row in rows))
        try:
            await self.engine.dispatch()
        except Exception:
            log.exception("Dispatch failed")

    async def run(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:
                log.exception("Compute worker iteration failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                pass
