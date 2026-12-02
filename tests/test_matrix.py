import unittest

from hub.compute.contracts import Job
from hub.compute.matrix import expand


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.job = Job("plan", "demo", "source", "revision", "run.py", config={"seed": 42})

    def test_cartesian_product(self):
        jobs = expand(self.job, {"model": ["a", "b"], "fold": [1, 2]})
        self.assertEqual(len(jobs), 4)
        self.assertEqual(len({job.id for job in jobs}), 4)
        self.assertTrue(all(job.config["seed"] == 42 for job in jobs))
        self.assertEqual(self.job.config, {"seed": 42})

    def test_deterministic_order(self):
        self.assertEqual(expand(self.job, {"a": [1], "b": [2]}),
                         expand(self.job, {"b": [2], "a": [1]}))

    def test_limit(self):
        with self.assertRaises(ValueError):
            expand(self.job, {"a": list(range(11)), "b": list(range(10))})

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            expand(self.job, {"a": [1, 1]})

    def test_empty_axis(self):
        with self.assertRaises(ValueError):
            expand(self.job, {"a": []})
