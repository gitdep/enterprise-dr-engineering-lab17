cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== VERIFY CONSUMER RECEIPT ====="
cat .dr-phase7/consumer-smoke/region-A.json

echo
echo "===== VERIFY MM2 DIRECTION ====="
grep -E '^(A->B|B->A)\.enabled' \
  deploy/kafka/config/mm2.properties

echo
echo "===== COMMIT ROUTER TO REGION A ====="
P7X_APPROVE=YES make p7x-commit P7X_TARGET=A
