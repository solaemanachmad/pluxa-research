"""Conservative notebook provider; ambiguous submissions remain reserved."""
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from hub.compute.contracts import Execution, Resource, State
from pc.journal import Journal


class KaggleProvider:
    name = "kaggle"

    def __init__(self, cli, journal_path, notebooks):
        self.cli = cli
        self.journal = Journal(journal_path)
        self.notebooks = dict(notebooks)
        self.lock = asyncio.Lock()

    async def resources(self):
        await self.cli.version()
        busy = any(row["state"] == "running" for row in self.journal.rows())
        return Resource(self.name, frozenset({"cpu"}), int(not busy))

    async def submit(self, job):
        key = (job.project, job.source, job.revision, job.entrypoint)
        if key not in self.notebooks or job.accelerator != "cpu":
            raise ValueError("Notebook is not registered for CPU execution")
        ref, directory = self.notebooks[key]
        self.cli.validate(ref)
        metadata = json.loads((Path(directory) / "kernel-metadata.json").read_text())
        if metadata.get("id") != ref or metadata.get("enable_gpu") not in (False, "false"):
            raise ValueError("Notebook metadata does not match registered CPU target")
        if job.config or job.datasets:
            raise ValueError("Dynamic notebook configuration is not supported")
        spec = json.dumps(asdict(job), sort_keys=True, allow_nan=False)
        async with self.lock:
            if self.journal.reserve(job.id, spec):
                # A timeout may occur after remote acceptance. Never retry blindly.
                await self.cli.push(directory)
            return await self.status(job.id)

    async def status(self, execution):
        row = next(row for row in self.journal.rows() if row["id"] == execution)
        # CLI status is notebook-scoped, not version-scoped. It cannot prove
        # that the observed result belongs to this submission.
        return Execution(execution, State(row["state"]))

    async def cancel(self, execution):
        raise RuntimeError("Version-scoped Kaggle cancellation is not supported")

    async def collect(self, execution):
        raise RuntimeError("Version-scoped output verification is required")
