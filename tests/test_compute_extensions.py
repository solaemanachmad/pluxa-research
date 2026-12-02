import unittest
from unittest.mock import AsyncMock, patch

from hub.compute.browser import handoff
from hub.compute.credentials import remote
from hub.compute.contracts import Registry, Execution, State
from hub.compute.reconcile import inspect
from hub.compute.runtime import runtime


class Extensions(unittest.IsolatedAsyncioTestCase):
    async def test_credentials(self):
        env = {"COMPUTE_PC_URL": "https://example.invalid", "COMPUTE_PC_TOKEN": "x"*32}
        provider, client = remote("pc", env)
        try:
            self.assertEqual(provider.name, "pc")
        finally:
            await client.aclose()
        with self.assertRaises(ValueError):
            remote("pc", dict(env, COMPUTE_KAGGLE_TOKEN="x"*32))
        with self.assertRaises(ValueError):
            remote("pc", dict(env, COMPUTE_PC_URL="http://example.invalid"))

    async def test_reconcile(self):
        registry = Registry()
        provider = AsyncMock()
        provider.name = "pc"
        provider.status.return_value = Execution("run", State.COMPLETED)
        registry.register(provider)
        row = {"state":"reconcile","provider":"pc","execution":"run"}
        self.assertEqual((await inspect(row, registry)).action, "collect")
        provider.status.return_value = Execution("other", State.COMPLETED)
        self.assertEqual((await inspect(row, registry)).action, "manual")

    def test_browser(self):
        self.assertEqual(handoff("owner/notebook")["state"], "manual_review")
        with self.assertRaises(ValueError):
            handoff("../invalid")

    async def test_runtime_cleanup(self):
        provider = AsyncMock()
        provider.name = "pc"
        client = AsyncMock()
        with patch("hub.compute.runtime.remote", return_value=(provider, client)), patch("hub.compute.runtime.Worker") as worker:
            worker.return_value.run = AsyncMock()
            async with runtime(object(), ["pc"]) as (_, registry):
                self.assertIs(registry.get("pc"), provider)
            client.aclose.assert_awaited_once()
            worker.return_value.run.assert_awaited_once()
