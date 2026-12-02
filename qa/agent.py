"""Deterministic QA agent for the Pluxa Research development lifecycle.

Runs trusted repository tests only. No model, provider or production API calls.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def assess(root: Path) -> dict:
    checks = {
        "syntax": [sys.executable, "-m", "compileall", "-q", "hub", "pc", "kaggle", "tests"],
        "regression": [sys.executable, "-m", "pytest", "-q", "tests"],
    }
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL", "HOME", "USERPROFILE"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    results = []
    for name, command in checks.items():
        try:
            process = subprocess.run(
                command, cwd=root, env=env, capture_output=True,
                text=True, timeout=180, check=False,
            )
            results.append({
                "check": name, "passed": process.returncode == 0,
                "output": (process.stdout + process.stderr)[-12000:],
            })
        except subprocess.TimeoutExpired:
            results.append({"check": name, "passed": False, "output": "Timed out"})
    return {"passed": all(item["passed"] for item in results), "checks": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = assess(Path(__file__).resolve().parents[1])
    payload = json.dumps(report, indent=2)
    if args.report:
        args.report.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
