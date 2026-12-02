"""Single-process scheduler prototype. Durable scheduling is a separate layer."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from hub.compute.contracts import Execution, Job, Registry, Result


@dataclass(frozen=True)
class Assignment:
    provider: str
    execution: Execution


class Scheduler:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self._assignments: dict[str, Assignment] = {}
        self._jobs: dict[str, Job] = {}
        self._lock = asyncio.Lock()

    async def submit(self, job: Job) -> Assignment | None:
        """Return None when no compatible capacity is available."""
        async with self._lock:
            if job.id in self._assignments:
                if self._jobs[job.id] != job:
                    raise ValueError("Job ID reused with different specification")
                return self._assignments[job.id]
            candidates = []
            for provider in self.registry.providers():
                resource = await provider.resources()
                if job.accelerator in resource.accelerators and resource.available > 0:
                    candidates.append((resource.available, provider.name, provider))
            if not candidates:
                return None
            _, _, provider = sorted(candidates, key=lambda item: (-item[0], item[1]))[0]
            execution = await provider.submit(job)
            assignment = Assignment(provider.name, execution)
            self._assignments[job.id] = assignment
            self._jobs[job.id] = job
            return assignment

    async def status(self, job_id: str) -> Execution:
        assignment = self._assignments[job_id]
        return await self.registry.get(assignment.provider).status(assignment.execution.id)

    async def cancel(self, job_id: str) -> Execution:
        assignment = self._assignments[job_id]
        return await self.registry.get(assignment.provider).cancel(assignment.execution.id)

    async def collect(self, job_id: str) -> Result:
        assignment = self._assignments[job_id]
        return await self.registry.get(assignment.provider).collect(assignment.execution.id)
