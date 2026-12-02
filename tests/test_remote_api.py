import unittest

import httpx
from fastapi import FastAPI

from hub.compute.adapter import RemoteProvider
from hub.compute.contracts import Job, Registry, State
from hub.compute.mock import MockProvider
from hub.compute.remote_api import router
from hub.compute.transport import HttpTransport


class RemoteApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_lifecycle(self):
        registry = Registry()
        mock = MockProvider(name="pc")
        registry.register(mock)
        app = FastAPI()
        token = "synthetic-test-token-" + "x" * 32
        app.include_router(router(registry, token))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            headers={"Authorization": "Bearer " + token},
        ) as client:
            provider = RemoteProvider("pc", HttpTransport(client, "https://worker.test"))
            self.assertGreater((await provider.resources()).available, 0)
            job = Job("test-job", "qa", "synthetic", "revision", "demo.py")
            run = await provider.submit(job)
            self.assertEqual((await provider.status(run.id)).state, State.RUNNING)
            await mock.finish(run.id)
            self.assertEqual((await provider.status(run.id)).state, State.COMPLETED)
            self.assertEqual((await provider.collect(run.id)).metrics, {"synthetic": 1.0})
            response = await client.get("https://worker.test/api/v2/compute/pc/resources",
                                        headers={"Authorization": "Bearer invalid"})
            self.assertEqual(response.status_code, 401)
