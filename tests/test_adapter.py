import unittest
from unittest.mock import AsyncMock

from hub.compute.adapter import RemoteProvider
from hub.compute.contracts import Job, Resource, Execution, State, Result


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_routes_operations(self):
        for name in ("pc", "kaggle"):
            transport = AsyncMock()
            provider = RemoteProvider(name, transport)
            job = Job("demo", "qa", "synthetic", "revision", "demo.py")
            resource = Resource(name, frozenset({"cpu"}), 1)
            run = Execution("run", State.RUNNING)
            transport.resources.return_value = resource
            transport.submit.return_value = run
            transport.status.return_value = run
            transport.cancel.return_value = Execution("run", State.CANCELLED)
            transport.collect.return_value = Result()
            self.assertEqual(await provider.resources(), resource)
            self.assertEqual(await provider.submit(job), run)
            self.assertEqual(await provider.status("run"), run)
            self.assertEqual((await provider.cancel("run")).state, State.CANCELLED)
            self.assertEqual(await provider.collect("run"), Result())
            transport.submit.assert_awaited_once_with(name, job)
            transport.status.assert_awaited_once_with(name, "run")
            transport.cancel.assert_awaited_once_with(name, "run")
            transport.collect.assert_awaited_once_with(name, "run")

    async def test_invalid_resources(self):
        transport = AsyncMock()
        provider = RemoteProvider("pc", transport)
        for resource in (Resource("kaggle", frozenset(), 1), Resource("pc", frozenset(), -1)):
            transport.resources.return_value = resource
            with self.assertRaises(ValueError):
                await provider.resources()
