git status --short

git apply --check ~/Downloads/dr-production-2.0-phase10.patch

git apply ~/Downloads/dr-production-2.0-phase10.patch

# Phase 10 unit tests
python3.12 -m unittest discover -s tests -p 'test_phase10_*.py' -v

# Regression Phase 8 và 9
python3.12 -m unittest discover -s tests -p 'test_phase8_*.py'
python3.12 -m unittest discover -s tests -p 'test_phase9_*.py'

# Compile
python3.12 -m compileall -q scripts/phase8 scripts/phase9 scripts/phase10 tests

# Deterministic exercise
python3.12 -m scripts.phase10.cli exercise
