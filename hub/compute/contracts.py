"""Provider-neutral compute contracts for research orchestration."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol


class State(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Job:
    id: str
    project: str
    source: str
    revision: str
    entrypoint: str
    accelerator: str = "cpu"
    datasets: tuple[str, ...] = ()
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Resource:
    provider: str
    accelerators: frozenset[str]
    available: int


@dataclass(frozen=True)
class Execution:
    id: str
    state: State


@dataclass(frozen=True)
class Result:
    metrics: dict[str, float] = field(default_factory=dict)
    artifacts: tuple[str, ...] = ()


class Provider(Protocol):
    name: str

    async def resources(self) -> Resource: ...
    async def submit(self, job: Job) -> Execution: ...
    async def status(self, execution: str) -> Execution: ...
    async def cancel(self, execution: str) -> Execution: ...
    async def collect(self, execution: str) -> Result: ...


class Registry:
    def __init__(self) -> None:
        self._providers: dict[str, Provider] = {}

    def register(self, provider: Provider) -> None:
        if provider.name in self._providers:
            raise ValueError(f"Duplicate provider: {provider.name}")
        self._providers[provider.name] = provider

    def get(self, name: str) -> Provider:
        return self._providers[name]

    def providers(self) -> tuple[Provider, ...]:
        return tuple(self._providers.values())
