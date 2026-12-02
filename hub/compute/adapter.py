"""Provider adapter for an authenticated remote worker transport."""
from typing import Protocol

from hub.compute.contracts import Execution, Job, Resource, Result


class Transport(Protocol):
    async def resources(self, provider: str) -> Resource: ...
    async def submit(self, provider: str, job: Job) -> Execution: ...
    async def status(self, provider: str, execution: str) -> Execution: ...
    async def cancel(self, provider: str, execution: str) -> Execution: ...
    async def collect(self, provider: str, execution: str) -> Result: ...


class RemoteProvider:
    def __init__(self, name: str, transport: Transport):
        if name not in {"pc", "kaggle"}:
            raise ValueError("Unsupported remote provider")
        self.name = name
        self.transport = transport

    async def resources(self) -> Resource:
        resource = await self.transport.resources(self.name)
        if resource.provider != self.name or resource.available < 0:
            raise ValueError("Invalid resource advertisement")
        return resource

    async def submit(self, job: Job) -> Execution:
        return await self.transport.submit(self.name, job)

    async def status(self, execution: str) -> Execution:
        return await self.transport.status(self.name, execution)

    async def cancel(self, execution: str) -> Execution:
        return await self.transport.cancel(self.name, execution)

    async def collect(self, execution: str) -> Result:
        return await self.transport.collect(self.name, execution)
