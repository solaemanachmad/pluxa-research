"""Versioned compute API; mount only on an authenticated worker service."""
from dataclasses import asdict
from hmac import compare_digest

from fastapi import APIRouter, Header, HTTPException, Depends

from hub.compute.contracts import Job, Registry


def router(registry: Registry, token: str) -> APIRouter:
    if not token or len(token) < 32:
        raise ValueError("A dedicated worker token of at least 32 characters is required")

    async def authorize(authorization: str = Header(default="")):
        if not compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(401, "Unauthorized")

    api = APIRouter(prefix="/api/v2/compute", dependencies=[Depends(authorize)])

    def provider(name):
        try:
            return registry.get(name)
        except KeyError:
            raise HTTPException(404, "Unknown provider") from None

    @api.get("/{name}/resources")
    async def resources(name: str):
        resource = await provider(name).resources()
        return {**asdict(resource), "accelerators": sorted(resource.accelerators)}

    @api.post("/{name}/jobs")
    async def submit(name: str, job: Job):
        return asdict(await provider(name).submit(job))

    @api.get("/{name}/jobs/{execution}")
    async def status(name: str, execution: str):
        return asdict(await provider(name).status(execution))

    @api.post("/{name}/jobs/{execution}/cancel")
    async def cancel(name: str, execution: str):
        return asdict(await provider(name).cancel(execution))

    @api.get("/{name}/jobs/{execution}/result")
    async def collect(name: str, execution: str):
        return asdict(await provider(name).collect(execution))

    return api
