import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "scripts" / "postgres-quorum" / "lib.sh"


class ShellSafetyTests(unittest.TestCase):
    def test_fence_evidence_guard_handles_missing_record_under_nounset(self):
        # The repository test workspace has no .dr-pg-quorum fence evidence.
        # The function should report that expected condition, not fail while
        # expanding a dependent local variable under `set -u`.
        result = subprocess.run(
            ["bash", "-c", f'source "{LIB}"; qassert_local_fence_evidence pg-a'],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no local fence evidence for pg-a", result.stderr)
        self.assertNotIn("unbound variable", result.stderr)

    def test_pg_rewind_requires_host_fencing_and_guards_stale_pid_cleanup(self):
        helper = ROOT / "deploy" / "postgres" / "rewind-entrypoint.sh"
        wrapper = ROOT / "scripts" / "postgres-quorum" / "rewind-old-primary.sh"
        helper_text = helper.read_text()
        wrapper_text = wrapper.read_text()
        self.assertIn('TARGET_FENCED=YES must be set', helper_text)
        self.assertIn('recorded_pgdata', helper_text)
        self.assertIn('rm -- "${pid_file}"', helper_text)
        self.assertIn('docker ps -q --filter "volume=${target_volume}"', wrapper_text)
        self.assertIn('-e TARGET_FENCED=YES', wrapper_text)


if __name__ == "__main__":
    unittest.main()
