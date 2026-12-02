"""HTTP transport for the versioned remote compute worker API."""
from dataclasses import asdict
from urllib.parse import quote, urlsplit

from hub.compute.contracts import Execution, Resource, Result, State


class HttpTransport:
    def __init__(self, client, base: str):
        url = urlsplit(base)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("An HTTPS worker endpoint is required")
        self.client = client
        self.base = base.rstrip("/") + "/api/v2/compute"

    async def request(self, method, provider, action, payload=None):
        if provider not in {"pc", "kaggle"}:
            raise ValueError("Unknown provider")
        response = await self.client.request(
            method, f"{self.base}/{provider}/{action}", json=payload,
            timeout=20.0, follow_redirects=False,
        )
        response.raise_for_status()
        return response.json()

    async def resources(self, provider):
        data = await self.request("GET", provider, "resources")
        return Resource(data["provider"], frozenset(data["accelerators"]), data["available"])

    async def submit(self, provider, job):
        data = await self.request("POST", provider, "jobs", asdict(job))
        return Execution(data["id"], State(data["state"]))

    @staticmethod
    def path(execution):
        if not execution or execution in {".", ".."}:
            raise ValueError("Invalid execution ID")
        return "jobs/" + quote(execution, safe="")

    async def status(self, provider, execution):
        data = await self.request("GET", provider, self.path(execution))
        return Execution(data["id"], State(data["state"]))

    async def cancel(self, provider, execution):
        data = await self.request("POST", provider, self.path(execution) + "/cancel")
        return Execution(data["id"], State(data["state"]))

    async def collect(self, provider, execution):
        data = await self.request("GET", provider, self.path(execution) + "/result")
        return Result(data["metrics"], tuple(data["artifacts"]))
