"""PostgreSQL job queue with transactional claims and fenced leases."""
from __future__ import annotations

import json
from dataclasses import asdict

from hub.compute.contracts import Job


class Queue:
    def __init__(self, pool) -> None:
        self.pool = pool

    async def create(self, job: Job) -> dict:
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """INSERT INTO compute_jobs (id, project, specification)
                   VALUES ($1, $2, $3::jsonb)
                   ON CONFLICT (id) DO NOTHING RETURNING *""",
                job.id, job.project, json.dumps(asdict(job)),
            )
            if row is None:
                raise ValueError("Job ID already exists")
            await self.event(conn, job.id, "draft")
            return dict(row)

    async def event(self, conn, job_id: str, state: str) -> None:
        await conn.execute(
            "INSERT INTO compute_events (job_id, state) VALUES ($1, $2)",
            job_id, state,
        )

    async def approve(self, job_id: str, project: str) -> bool:
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """UPDATE compute_jobs SET state='queued', updated_at=now()
                   WHERE id=$1 AND project=$2 AND state='draft' RETURNING id""",
                job_id, project,
            )
            if row:
                await self.event(conn, job_id, "queued")
            return row is not None

    async def claim(self, owner: str, seconds: int = 60) -> dict | None:
        if not owner or seconds < 1:
            raise ValueError("Invalid lease")
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """WITH candidate AS (
                       SELECT id FROM compute_jobs WHERE state='queued'
                       ORDER BY updated_at, id FOR UPDATE SKIP LOCKED LIMIT 1
                   )
                   UPDATE compute_jobs j SET state='dispatching', lease_owner=$1,
                       lease_until=now()+$2::integer*interval '1 second',
                       fence=fence+1, updated_at=now()
                   FROM candidate WHERE j.id=candidate.id RETURNING j.*""",
                owner, seconds,
            )
            if row:
                await self.event(conn, row["id"], "dispatching")
            return dict(row) if row else None

    async def renew(self, job_id: str, owner: str, fence: int, seconds: int = 60) -> bool:
        if seconds < 1:
            raise ValueError("Invalid lease duration")
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """UPDATE compute_jobs SET lease_until=now()+$4::integer*interval '1 second',
                       updated_at=now()
                   WHERE id=$1 AND lease_owner=$2 AND fence=$3 AND lease_until>now()
                       AND state IN ('dispatching','running','collecting') RETURNING id""",
                job_id, owner, fence, seconds,
            )
            return row is not None

    async def recover(self) -> int:
        """Requeue unsent claims; quarantine uncertain external executions."""
        async with self.pool.acquire() as conn, conn.transaction():
            rows = await conn.fetch(
                """UPDATE compute_jobs SET state=CASE WHEN state='dispatching' AND provider IS NULL AND execution IS NULL THEN 'queued' ELSE 'reconcile' END, lease_owner=NULL,
                       lease_until=NULL, fence=fence+1, updated_at=now()
                   WHERE state IN ('dispatching','running','collecting')
                       AND lease_until<=now() RETURNING id, state"""
            )
            for row in rows:
                await self.event(conn, row["id"], row["state"])
            return len(rows)

    async def transition(self, job_id: str, owner: str, fence: int,
                         previous: str, state: str, provider: str | None = None,
                         execution: str | None = None, result: dict | None = None) -> bool:
        allowed = {
            "dispatching": {"running", "queued", "reconcile"},
            "running": {"collecting", "failed", "cancelled", "reconcile"},
            "collecting": {"completed", "reconcile"},
        }
        if state not in allowed.get(previous, set()):
            raise ValueError("Invalid state transition")
        release = state in {"queued", "completed", "failed", "cancelled", "reconcile"}
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """UPDATE compute_jobs SET state=$5,
                       provider=COALESCE($6, provider), execution=COALESCE($7, execution),
                       result=COALESCE($8::jsonb, result),
                       lease_owner=CASE WHEN $9 THEN NULL ELSE lease_owner END,
                       lease_until=CASE WHEN $9 THEN NULL ELSE lease_until END,
                       updated_at=now()
                   WHERE id=$1 AND lease_owner=$2 AND fence=$3 AND state=$4
                       AND lease_until>now() RETURNING id""",
                job_id, owner, fence, previous, state, provider, execution,
                json.dumps(result) if result is not None else None, release,
            )
            if row:
                await self.event(conn, job_id, state)
            return row is not None

    async def owned(self, owner: str) -> list[dict]:
        """Return live executions assigned to this worker."""
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT * FROM compute_jobs WHERE lease_owner=$1
                   AND state='running' AND lease_until>now()
                   ORDER BY updated_at, id""", owner,
            )
            return [dict(row) for row in rows]

    async def select(self, job_id: str, owner: str, fence: int, provider: str) -> bool:
        """Record dispatch intent before contacting the external provider."""
        if not provider:
            raise ValueError("Provider required")
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """UPDATE compute_jobs SET provider=$4, updated_at=now()
                   WHERE id=$1 AND lease_owner=$2 AND fence=$3
                   AND state='dispatching' AND lease_until>now()
                   AND provider IS NULL RETURNING id""",
                job_id, owner, fence, provider,
            )
            if row:
                await self.event(conn, job_id, "dispatching")
            return row is not None
