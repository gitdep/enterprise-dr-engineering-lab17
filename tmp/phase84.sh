
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PHASE 7 TESTS ====="
make p7-test

echo
echo "===== KAFKA TOPIC UNIT TESTS ====="
python3 -m unittest discover \
  -s tests \
  -p 'test_kafka_consumer_topics.py' \
  -v

echo
echo "===== PHASE 7 CONTROLLER STATUS ====="
python3 scripts/phase7/controller.py status

echo
echo "===== PHASE 7.3 ORCHESTRATOR STATUS ====="
python3 scripts/phase7/orchestrator.py status

echo
echo "===== PERSISTED CONTROLLER STATE ====="
python3 -m json.tool .dr-phase7/state.json

echo
echo "===== REGION A CONSUMER RECEIPT ====="
python3 -m json.tool .dr-phase7/consumer-smoke/region-A.json

echo
echo "===== REGION B CONSUMER RECEIPT ====="
python3 -m json.tool .dr-phase7/consumer-smoke/region-B.json

echo
echo "===== LAST 12 AUDIT EVENTS ====="
tail -n 12 .dr-phase7/events.jsonl

echo
echo "===== PHASE 8 FILE INVENTORY ====="
find .dr-phase8 -maxdepth 3 -type f -print 2>/dev/null | sort

