"""Register compute tools for a server with a trusted, fixed project scope."""
from uuid import uuid4

from hub.compute.contracts import Job


def register(mcp, queue, project):
    if not project:
        raise ValueError("Trusted project scope required")

    @mcp.tool()
    async def compute_draft(source: str, revision: str, entrypoint: str,
                            accelerator: str = "cpu") -> dict:
        """Create a draft only; approval must occur outside this tool."""
        job = Job(str(uuid4()), project, source, revision, entrypoint, accelerator)
        row = await queue.create(job)
        return {"id": row["id"], "state": row["state"]}

    @mcp.tool()
    async def compute_status(job_id: str) -> dict:
        """Read an execution in the configured project."""
        async with queue.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, state, provider, execution, result FROM compute_jobs WHERE id=$1 AND project=$2",
                job_id, project,
            )
        return dict(row) if row else {"error": "Job not found"}
