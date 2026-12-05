import unittest
from scripts.phase9.exercise import run_authority_exercise


class Phase9ExerciseTests(unittest.TestCase):
    def test_local_authority_exercise_passes(self):
        report = run_authority_exercise()
        self.assertTrue(report["passed"], report)
        self.assertGreaterEqual(len(report["scenarios"]), 8)
        self.assertTrue(report["limitations"])
