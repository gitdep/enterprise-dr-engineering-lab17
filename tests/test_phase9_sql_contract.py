from pathlib import Path
import unittest


SQL_PATH = Path(__file__).parents[1] / "scripts" / "phase9" / "sql" / "001_writer_fencing.sql"


class Phase9PostgresSQLContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = SQL_PATH.read_text(encoding="utf-8")

    def test_fence_checks_login_principal_against_active_authority(self):
        self.assertIn("WHERE login_role = session_user::name", self.sql)
        self.assertIn("principal_epoch <> active_epoch", self.sql)
        self.assertIn("principal_token <> active_token", self.sql)

    def test_lease_skew_margin_is_enforced(self):
        self.assertIn("lease_expiry - make_interval(secs => skew_seconds)", self.sql)

    def test_business_ledger_tables_are_covered(self):
        for table in ("processed_events", "payment_effects", "consumer_delivery_attempts"):
            self.assertIn(table, self.sql)

    def test_sql_documents_security_boundary(self):
        self.assertIn("SECURITY DEFINER", self.sql)
        self.assertIn("REVOKE ALL", self.sql)
