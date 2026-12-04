echo "===== MM2 CONFIG ====="
grep -n -C 3 -E 'replication-probe|topics=|groups=' \
  deploy/kafka/config/mm2.properties

echo
echo "===== TOPIC / GATE IMPLEMENTATION ====="
grep -n -C 5 -E \
  'replication-probe|mirrored_topic_caught_up|consumer_group_offsets_translated' \
  scripts/phase7/orchestrator.py

echo
echo "===== TOPIC CREATION REFERENCES ====="
grep -Rni -E 'replication-probe' \
  deploy/kafka scripts/phase7 tests
