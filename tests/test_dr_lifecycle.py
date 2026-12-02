import tempfile
import unittest
from pathlib import Path

from dr_lab.control import initialize_lab, load_control
from dr_lab.operations import (
    failback_abort,
    failback_cutover,
    failback_prepare,
    failover,
    set_region_availability,
    status,
)
from dr_lab.store import DRLabError, create_transfer, replicate, validate_region


class DRLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "lab"
        initialize_lab(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, region="A", epoch=1, key="k1", amount=1000):
        return create_transfer(
            self.home, region, epoch, f"tx-{key}", key, "alice", "bob", amount
        )

    def test_replication_and_zero_loss_failover(self):
        self.write()
        self.assertEqual(replicate(self.home, "A", "B"), 1)
        set_region_availability(self.home, "A", False)
        result = failover(self.home, "B", max_rpo_transactions=0)
        self.assertEqual(result["simulated_transaction_gap"], 0)
        state = load_control(self.home)
        self.assertEqual(state["active_region"], "B")
        self.assertEqual(state["epoch"], 2)
        self.assertTrue(state["writes_enabled"])
        self.write(region="B", epoch=2, key="k2", amount=500)
        self.assertEqual(validate_region(self.home, "B")["transactions"], 2)

    def test_failover_blocks_when_rpo_gate_fails(self):
        self.write()
        set_region_availability(self.home, "A", False)
        with self.assertRaisesRegex(DRLabError, "RPO gate failed"):
            failover(self.home, "B", max_rpo_transactions=0)
        with self.assertRaisesRegex(DRLabError, "ACCEPT-DATA-LOSS"):
            failover(
                self.home, "B", max_rpo_transactions=0,
                accept_data_loss=True, confirmation="wrong",
            )
        result = failover(
            self.home, "B", max_rpo_transactions=0,
            accept_data_loss=True, confirmation="ACCEPT-DATA-LOSS",
        )
        self.assertEqual(result["simulated_transaction_gap"], 1)

    def test_stale_writer_is_rejected_after_failover(self):
        self.write()
        replicate(self.home, "A", "B")
        set_region_availability(self.home, "A", False)
        failover(self.home, "B")
        set_region_availability(self.home, "A", True)
        with self.assertRaisesRegex(DRLabError, "not the active writer"):
            self.write(region="A", epoch=1, key="stale")
        with self.assertRaisesRegex(DRLabError, "Stale writer epoch"):
            self.write(region="B", epoch=1, key="stale-epoch")

    def test_full_failover_then_failback(self):
        self.write(key="before")
        replicate(self.home, "A", "B")
        set_region_availability(self.home, "A", False)
        failover(self.home, "B")
        self.write(region="B", epoch=2, key="during-dr", amount=2500)
        set_region_availability(self.home, "A", True)
        result = failback_prepare(self.home, "A")
        self.assertTrue(result["writes_frozen"])
        self.assertEqual(result["transactions_replicated"], 1)
        with self.assertRaisesRegex(DRLabError, "Writes are frozen"):
            self.write(region="B", epoch=2, key="during-freeze")
        cutover = failback_cutover(self.home)
        self.assertEqual(cutover["new_primary"], "A")
        self.assertEqual(cutover["new_epoch"], 3)
        self.write(region="A", epoch=3, key="after-failback", amount=100)
        validate_region(self.home, "A")
        self.assertEqual(load_control(self.home)["active_region"], "A")

    def test_failback_reseeds_old_primary_after_accepted_data_loss(self):
        # A contains a transaction that never reached B. This simulator allows an
        # explicit data-loss acceptance to demonstrate why A must be rebuilt from B.
        self.write(key="unreplicated-tail", amount=1000)
        set_region_availability(self.home, "A", False)
        failover(
            self.home, "B", max_rpo_transactions=0,
            accept_data_loss=True, confirmation="ACCEPT-DATA-LOSS",
        )
        self.write(region="B", epoch=2, key="accepted-in-dr", amount=500)
        set_region_availability(self.home, "A", True)
        prepared = failback_prepare(self.home, "A")
        self.assertTrue(prepared["target_reseeded_from_authoritative_source"])
        self.assertEqual(validate_region(self.home, "A")["transactions"], 1)
        self.assertEqual(validate_region(self.home, "B")["transactions"], 1)
        failback_cutover(self.home)
        self.assertEqual(load_control(self.home)["active_region"], "A")

    def test_failback_abort_resumes_dr_primary(self):
        replicate(self.home, "A", "B")
        set_region_availability(self.home, "A", False)
        failover(self.home, "B")
        set_region_availability(self.home, "A", True)
        failback_prepare(self.home, "A")
        result = failback_abort(self.home)
        self.assertEqual(result["active_region"], "B")
        self.assertTrue(load_control(self.home)["writes_enabled"])
        self.write(region="B", epoch=2, key="after-abort")

    def test_double_entry_and_hash_chain_validation(self):
        self.write(amount=1234)
        self.write(key="k2", amount=2345)
        result = validate_region(self.home, "A")
        self.assertEqual(result["debits_minor"], 3579)
        self.assertEqual(result["credits_minor"], 3579)
        self.assertEqual(result["ledger_entries"], 4)

    def test_status_reports_replication_gap(self):
        self.write()
        current = status(self.home)
        self.assertEqual(current["replication_gap_transactions"], 1)
        replicate(self.home, "A", "B")
        current = status(self.home)
        self.assertEqual(current["replication_gap_transactions"], 0)


if __name__ == "__main__":
    unittest.main()
