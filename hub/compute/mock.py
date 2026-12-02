"""In-memory provider for deterministic orchestration tests."""
from __future__ import annotations

import asyncio

from hub.compute.contracts import Execution, Job, Resource, Result, State


class MockProvider:
    def __init__(self, name: str = "mock", capacity: int = 1,
                 accelerators: frozenset[str] = frozenset({"cpu"})) -> None:
        if capacity < 1:
            raise ValueError("Capacity must be positive")
        self.name = name
        self.capacity = capacity
        self.accelerators = accelerators
        self._runs: dict[str, Execution] = {}
        self._jobs: dict[str, Job] = {}
        self._lock = asyncio.Lock()

    async def resources(self) -> Resource:
        async with self._lock:
            active = sum(run.state == State.RUNNING for run in self._runs.values())
            return Resource(self.name, self.accelerators, self.capacity - active)

    async def submit(self, job: Job) -> Execution:
        async with self._lock:
            if job.id in self._runs:
                if self._jobs[job.id] != job:
                    raise ValueError("Job ID reused with different specification")
                return self._runs[job.id]
            if job.accelerator not in self.accelerators:
                raise ValueError("Unsupported accelerator")
            if sum(run.state == State.RUNNING for run in self._runs.values()) >= self.capacity:
                raise RuntimeError("Provider at capacity")
            run = Execution(job.id, State.RUNNING)
            self._runs[job.id] = run
            self._jobs[job.id] = job
            return run

    async def status(self, execution: str) -> Execution:
        async with self._lock:
            return self._runs[execution]

    async def cancel(self, execution: str) -> Execution:
        async with self._lock:
            run = self._runs[execution]
            if run.state == State.RUNNING:
                run = Execution(execution, State.CANCELLED)
                self._runs[execution] = run
            return run

    async def finish(self, execution: str, success: bool = True) -> Execution:
        async with self._lock:
            run = self._runs[execution]
            if run.state == State.RUNNING:
                run = Execution(execution, State.COMPLETED if success else State.FAILED)
                self._runs[execution] = run
            return run

    async def collect(self, execution: str) -> Result:
        if (await self.status(execution)).state != State.COMPLETED:
            raise RuntimeError("Execution not completed")
        return Result(metrics={"synthetic": 1.0})
