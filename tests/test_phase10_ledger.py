from __future__ import annotations

import unittest

from scripts.phase10.ledger import BusinessLedgerReconciler


class FakePostgres:
    def __init__(self, results):
        self.results = results

    def query(self, region, sql, *, timeout=25):
        value = self.results[region]
        if isinstance(value, Exception):
            raise value
        return value


class LedgerReconciliationTests(unittest.TestCase):
    def test_same_region_ledger_digests_pass(self):
        value = "10|10|aaa|10|10|bbb|0|0|12|ccc"
        report = BusinessLedgerReconciler(FakePostgres({"A": value, "B": value})).reconcile()
        self.assertEqual(report.status, "PASS")
        self.assertTrue(report.cross_region_digest_match)

    def test_region_digest_mismatch_fails(self):
        a = "10|10|aaa|10|10|bbb|0|0|12|ccc"
        b = "10|10|different|10|10|bbb|0|0|12|ccc"
        report = BusinessLedgerReconciler(FakePostgres({"A": a, "B": b})).reconcile()
        self.assertEqual(report.status, "FAIL")
        self.assertFalse(report.cross_region_digest_match)

    def test_processed_without_effect_fails(self):
        a = "10|10|aaa|10|10|bbb|1|0|12|ccc"
        report = BusinessLedgerReconciler(FakePostgres({"A": a, "B": a})).reconcile()
        self.assertEqual(report.status, "FAIL")
        self.assertTrue(any("without payment effects" in x for x in report.blockers))

    def test_duplicate_idempotency_key_fails(self):
        a = "10|9|aaa|10|10|bbb|0|0|12|ccc"
        report = BusinessLedgerReconciler(FakePostgres({"A": a, "B": a})).reconcile()
        self.assertEqual(report.status, "FAIL")

    def test_missing_schema_is_unknown_not_pass(self):
        report = BusinessLedgerReconciler(FakePostgres({"A": RuntimeError("relation missing"), "B": RuntimeError("relation missing")})).reconcile()
        self.assertEqual(report.status, "UNKNOWN")

    def test_wrong_query_field_count_is_unknown(self):
        report = BusinessLedgerReconciler(FakePostgres({"A": "1|2", "B": "1|2"})).reconcile()
        self.assertEqual(report.status, "UNKNOWN")

    def test_delivery_attempt_digest_mismatch_fails(self):
        a = "10|10|aaa|10|10|bbb|0|0|12|ccc"
        b = "10|10|aaa|10|10|bbb|0|0|12|different"
        report = BusinessLedgerReconciler(FakePostgres({"A": a, "B": b})).reconcile()
        self.assertEqual(report.status, "FAIL")
        self.assertFalse(report.cross_region_digest_match)


if __name__ == "__main__":
    unittest.main()
