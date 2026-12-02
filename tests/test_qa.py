"""Unit tests for the QA agent without executing external jobs."""
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from qa.agent import assess


class TestQA(unittest.TestCase):
    @patch("qa.agent.subprocess.run")
    def test_success(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "ok", "")
        report = assess(Path("."))
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["checks"]), 2)

    @patch("qa.agent.subprocess.run")
    def test_failure(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 1, "", "failed"),
        ]
        self.assertFalse(assess(Path("."))["passed"])

    @patch("qa.agent.subprocess.run")
    def test_timeout(self, run):
        run.side_effect = subprocess.TimeoutExpired([], 180)
        self.assertFalse(assess(Path("."))["passed"])
