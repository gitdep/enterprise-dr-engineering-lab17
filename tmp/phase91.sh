# Trong enterprise-dr-engineering-lab17

git status --short

git apply --check ~/Downloads/dr-production-2.0-phase9.patch

git apply ~/Downloads/dr-production-2.0-phase9.patch

# Phase 9 tests
python3.12 -m unittest discover -s tests -p 'test_phase9_*.py' -v

# Phase 8 regression
python3.12 -m unittest discover -s tests -p 'test_phase8_*.py' -v

# Compile
python3.12 -m compileall -q scripts/phase8 scripts/phase9 tests

# Automated Phase 9 exercise
python3.12 -m scripts.phase9.cli exercise
