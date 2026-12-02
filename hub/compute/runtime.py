"""Explicit lifecycle for the compute orchestration service."""
import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

from hub.compute.contracts import Registry
from hub.compute.credentials import remote
from hub.compute.engine import Engine
from hub.compute.queue import Queue
from hub.compute.worker import Worker


@asynccontextmanager
async def runtime(pool, providers, environment=None):
    registry = Registry()
    clients = []
    stop = asyncio.Event()
    task = None
    try:
        for name in providers:
            provider, client = remote(name, environment)
            clients.append(client)
            registry.register(provider)
        if not clients:
            raise ValueError("At least one compute provider is required")
        queue = Queue(pool)
        engine = Engine(queue, registry, owner=str(uuid4()))
        task = asyncio.create_task(Worker(engine).run(stop))
        yield queue, registry
    finally:
        stop.set()
        try:
            if task is not None:
                await task
        finally:
            for client in clients:
                await client.aclose()
