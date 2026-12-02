import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from hub.compute.kagglecli import KaggleCLI


class KaggleCLITests(unittest.IsolatedAsyncioTestCase):
    async def test_status(self):
        cli = KaggleCLI()
        cli.run = AsyncMock(return_value="complete")
        self.assertEqual(await cli.status("owner/notebook"), "complete")
        cli.run.assert_awaited_once_with("kernels", "status", "owner/notebook")

    async def test_invalid_reference(self):
        cli = KaggleCLI()
        cli.run = AsyncMock()
        for ref in ("../notebook", "--help", "owner/a/b", "owner/a;cmd"):
            with self.assertRaises(ValueError):
                await cli.status(ref)
        cli.run.assert_not_called()

    async def test_push_metadata(self):
        cli = KaggleCLI()
        cli.run = AsyncMock()
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                await cli.push(root)
            Path(root, "kernel-metadata.json").write_text("{}")
            await cli.push(root)
            cli.run.assert_awaited_once_with("kernels", "push", "-p", str(Path(root).resolve()))

    async def test_output_requires_empty_directory(self):
        cli = KaggleCLI()
        cli.run = AsyncMock()
        with tempfile.TemporaryDirectory() as root:
            Path(root, "existing").touch()
            with self.assertRaises(ValueError):
                await cli.output("owner/notebook", root)
            cli.run.assert_not_called()
