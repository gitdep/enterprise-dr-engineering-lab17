python3.12 -m unittest discover \
  -s tests \
  -p 'test_phase10_postgres.py' -v

python3.12 -m compileall -q scripts/phase10 tests
