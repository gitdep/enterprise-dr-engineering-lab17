cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PYTHON VERSION ====="
python3.12 --version

echo
echo "===== PHASE 8.1 TESTS ====="
python3.12 -m unittest discover \
  -s tests \
  -p 'test_phase8_*.py' \
  -v

echo
echo "===== PHASE 8.1 CLI DEMO ====="
python3.12 -m scripts.phase8.cli demo

echo
echo "===== COMPILE VALIDATION ====="
python3.12 -m compileall -q scripts/phase8 tests/test_phase8_state_machine.py

echo "PHASE 8.1 VALIDATION COMPLETED"
