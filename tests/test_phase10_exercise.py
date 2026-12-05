from __future__ import annotations

import unittest

from scripts.phase10.exercise import run_data_recovery_exercise


class Phase10ExerciseTests(unittest.TestCase):
    def test_data_recovery_exercise_passes_all_scenarios(self):
        result = run_data_recovery_exercise()
        self.assertTrue(result["passed"])
        self.assertEqual(result["scenario_count"], 7)
        self.assertTrue(all(item["passed"] for item in result["scenarios"]))

    def test_exercise_explicitly_documents_live_runtime_limitations(self):
        result = run_data_recovery_exercise()
        joined = " ".join(result["limitations"])
        self.assertIn("does not contact", joined)
        self.assertIn("PITR", joined)
        self.assertIn("separate recovery profile", joined)
        self.assertIn("Phase 7.3 A/B", joined)


if __name__ == "__main__":
    unittest.main()
