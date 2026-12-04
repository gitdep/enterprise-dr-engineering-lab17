cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== FAILOVER RUNBOOK REFERENCES ====="

grep -RniE \
  "freeze|producer|consumer|promote|fencing|failover|failback" \
  docs scripts Makefile \
  --exclude-dir=__pycache__ \
  2>/dev/null | head -200

echo
echo "===== PHASE 7.3 MAKE TARGETS ====="

grep -nE 'p7x-|pg-failover|pg-promote|p5-' Makefile
