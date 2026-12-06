
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PYTHON EXECUTABLES ====="
for py in python python3 python3.11 python3.12; do
  if command -v "$py" >/dev/null 2>&1; then
    echo "--- $py ---"
    command -v "$py"
    "$py" --version
    "$py" -c 'import sys; print(sys.executable)'
  fi
done

echo
echo "===== SRC DIRECTORY ====="
find src -maxdepth 4 -type f -print | sort

echo
echo "===== EXISTING DR LIFECYCLE TEST ====="
sed -n '1,360p' tests/test_dr_lifecycle.py

echo
echo "===== EXISTING DR_LAB SOURCE ====="
if [ -d src/dr_lab ]; then
  for f in src/dr_lab/*.py; do
    [ -f "$f" ] || continue
    echo "===== $f ====="
    sed -n '1,300p' "$f"
  done
fi

echo
echo "===== EXISTING STATE MACHINE / LIFECYCLE SYMBOLS ====="
grep -RInE \
  'class .*State|StateMachine|transition|failover|failback|recovery|workflow' \
  src/dr_lab tests/test_dr_lifecycle.py 2>/dev/null || true

echo
echo "===== EXISTING TEST CONFIGURATION ====="
grep -nE '^\[tool\.|pythonpath|testpaths|pytest|unittest' pyproject.toml

