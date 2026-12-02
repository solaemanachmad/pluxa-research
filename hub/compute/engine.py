"""Durable dispatch and polling for bounded provider calls."""
from __future__ import annotations

import asyncio
import json
from dataclasses import asdict

from hub.compute.contracts import Job, Registry, State
from hub.compute.queue import Queue


class Engine:
    def __init__(self, queue: Queue, registry: Registry, owner: str) -> None:
        self.queue = queue
        self.registry = registry
        self.owner = owner

    async def dispatch(self) -> bool:
        row = await self.queue.claim(self.owner, seconds=120)
        if row is None:
            return False
        key = (row["id"], self.owner, row["fence"])
        try:
            spec = row["specification"]
            spec = json.loads(spec) if isinstance(spec, str) else dict(spec)
            spec["datasets"] = tuple(spec.get("datasets", ()))
            job = Job(**spec)
            candidates = []
            for provider in self.registry.providers():
                resource = await asyncio.wait_for(provider.resources(), 10)
                if job.accelerator in resource.accelerators and resource.available > 0:
                    candidates.append((resource.available, provider.name, provider))
            if not candidates:
                await self.queue.transition(*key, "dispatching", "queued")
                return False
            _, name, provider = sorted(candidates, key=lambda item: (-item[0], item[1]))[0]
            if not await self.queue.renew(*key, seconds=120):
                return False
            if not await self.queue.select(*key, provider=name):
                return False
            run = await asyncio.wait_for(provider.submit(job), 30)
            return await self.queue.transition(
                *key, "dispatching", "running", provider=name, execution=run.id,
            )
        except Exception:
            await self.queue.transition(*key, "dispatching", "reconcile")
            raise

    async def poll(self, row: dict) -> bool:
        key = (row["id"], self.owner, row["fence"])
        if not await self.queue.renew(*key, seconds=120):
            return False
        provider = self.registry.get(row["provider"])
        run = await asyncio.wait_for(provider.status(row["execution"]), 30)
        if run.id != row['execution']:
            await self.queue.transition(*key, 'running', 'reconcile')
            return False
        if run.state in {State.FAILED, State.CANCELLED}:
            return await self.queue.transition(*key, "running", run.state.value)
        if run.state != State.COMPLETED:
            return False
        if not await self.queue.transition(*key, "running", "collecting"):
            return False
        try:
            result = await asyncio.wait_for(provider.collect(run.id), 30)
            return await self.queue.transition(
                *key, "collecting", "completed", result=asdict(result),
            )
        except Exception:
            await self.queue.transition(*key, "collecting", "reconcile")
            raise
