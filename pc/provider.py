"""Local CPU provider for explicitly registered research scripts.

Single-process prototype: interrupted runs require reconciliation.
"""
import asyncio
import hashlib
from dataclasses import asdict
import json
import math

from hub.compute.contracts import Execution, Job, Resource, Result, State
from hub.compute.collector import Collector
from pc.runner import execute_job
from pc.journal import Journal
from pathlib import Path


class LocalProvider:
    name = "pc"

    def __init__(self, work_dir, scripts, timeout=3600, artifact_root=None):
        self.work_dir = work_dir
        self.scripts = dict(scripts)
        self.timeout = timeout
        self.collector = Collector(artifact_root) if artifact_root is not None else None
        self.runs = {}
        self.specs = {}
        self.results = {}
        self.tasks = {}
        self.lock = asyncio.Lock()
        self.journal = Journal(Path(work_dir) / 'compute.sqlite3')
        for row in self.journal.rows():
            self.specs[row['id']] = row['spec']
            self.runs[row['id']] = Execution(row['id'], State(row['state']))
            if row['metrics'] is not None:
                self.results[row['id']] = Result(metrics=json.loads(row['metrics']))

    async def resources(self):
        async with self.lock:
            busy = any(run.state == State.RUNNING for run in self.runs.values())
            return Resource(self.name, frozenset({"cpu"}), int(not busy))

    async def submit(self, job: Job):
        spec = json.dumps(asdict(job), sort_keys=True, allow_nan=False)
        async with self.lock:
            if job.id in self.runs:
                if self.specs[job.id] != spec:
                    raise ValueError("Conflicting job specification")
                return self.runs[job.id]
            key = (job.project, job.source, job.revision, job.entrypoint)
            if key not in self.scripts or job.accelerator != "cpu" or job.datasets:
                raise ValueError("Job is not registered for local CPU execution")
            if any(run.state == State.RUNNING for run in self.runs.values()):
                raise RuntimeError("PC is busy")
            if not self.journal.reserve(job.id, spec):
                raise RuntimeError('Execution already reserved; reload journal')
            self.specs[job.id] = spec
            self.runs[job.id] = Execution(job.id, State.RUNNING)
            self.tasks[job.id] = asyncio.create_task(self.execute(job, self.scripts[key]))
            return self.runs[job.id]

    async def execute(self, job, script):
        try:
            run_id = "exp-" + hashlib.sha256(job.id.encode()).hexdigest()
            output = await asyncio.to_thread(execute_job,
                {"id": run_id, "script": script, "config": job.config},
                self.work_dir, self.timeout)
            metrics = output["metrics"]
            if not isinstance(metrics, dict) or any(
                not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)
                for v in metrics.values()
            ):
                raise ValueError("Invalid metrics")
            async with self.lock:
                state = State.COMPLETED if output["status"] == "completed" else State.FAILED
                self.journal.finish(job.id, state.value, metrics)
                self.results[job.id] = Result(metrics=metrics)
                self.runs[job.id] = Execution(job.id, state)
        except Exception:
            async with self.lock:
                self.journal.finish(job.id, 'failed')
                self.runs[job.id] = Execution(job.id, State.FAILED)

    async def status(self, execution):
        async with self.lock:
            return self.runs[execution]

    async def cancel(self, execution):
        run = await self.status(execution)
        if run.state == State.RUNNING:
            raise RuntimeError("Active subprocess cancellation is not supported")
        return run

    async def collect(self, execution):
        async with self.lock:
            if self.runs[execution].state != State.COMPLETED:
                raise RuntimeError("Execution not completed")
            result = self.results[execution]
            if self.collector is None:
                return result
            spec = json.loads(self.specs[execution])
            spec['datasets'] = tuple(spec['datasets'])
            job = Job(**spec)
            directory = Path(self.work_dir) / ('exp-' + hashlib.sha256(execution.encode()).hexdigest())
        digest = await asyncio.to_thread(self.collector.collect, job, self.name, execution, directory)
        return Result(metrics=result.metrics, artifacts=(digest,))
