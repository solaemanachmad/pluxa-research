"""Kaggle CLI gateway using the worker's existing local authentication."""
import asyncio
import re
from pathlib import Path


class KaggleCLI:
    def __init__(self, executable="kaggle", timeout=120):
        self.executable = executable
        self.timeout = timeout

    @staticmethod
    def validate(ref):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9][A-Za-z0-9_-]*", ref):
            raise ValueError("Invalid Kaggle notebook reference")
        return ref

    async def run(self, *args):
        process = await asyncio.create_subprocess_exec(
            self.executable, *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), self.timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            if process.returncode is None:
                process.kill()
            await process.communicate()
            raise
        if process.returncode:
            raise RuntimeError("Kaggle CLI command failed")
        return stdout.decode("utf-8", errors="replace").strip()

    async def version(self):
        return await self.run("--version")

    async def status(self, ref):
        return await self.run("kernels", "status", self.validate(ref))

    async def push(self, directory):
        root = Path(directory).resolve(strict=True)
        if not (root / "kernel-metadata.json").is_file():
            raise ValueError("Notebook metadata is required")
        return await self.run("kernels", "push", "-p", str(root))

    async def output(self, ref, directory):
        root = Path(directory).resolve(strict=True)
        if not root.is_dir() or any(root.iterdir()):
            raise ValueError("Output requires an empty directory")
        return await self.run("kernels", "output", self.validate(ref), "-p", str(root))
