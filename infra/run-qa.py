"""Run the explicit compute QA suites and propagate failures."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

SUITES = (
    "test_compute.py", "test_engine.py", "test_worker.py",
    "test_adapter.py", "test_remote_api.py", "test_local_provider.py",
    "test_kaggle_cli.py", "test_artifacts.py", "test_collector.py",
    "test_queue.py",
)


def main():
    if not os.environ.get("PLUXA_TEST_DATABASE"):
        raise RuntimeError("Dedicated QA database required")
    root = Path(__file__).resolve().parent
    if not (root / "tests").is_dir():
        root = root.parent
    os.chdir(root)
    failed = []
    for pattern in SUITES:
        if not (root / "tests" / pattern).is_file():
            raise RuntimeError("Missing test suite: " + pattern)
        print("Running", pattern, flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pattern, "-v"],
            timeout=120, check=False,
        )
        if result.returncode:
            failed.append(pattern)
    print("Failed suites:", failed, flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
