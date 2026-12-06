# PostgreSQL A/B: writer, standby, timeline, WAL
python3.12 -m scripts.phase10.cli inspect-postgres

# Kafka A/B: broker, topics, consumer offsets
python3.12 -m scripts.phase10.cli inspect-kafka --region both

# Business ledger A/B
python3.12 -m scripts.phase10.cli ledger-reconcile

# WAL archive/PITR capability
python3.12 -m scripts.phase10.cli pitr-preflight

# Combined recovery point report
python3.12 -m scripts.phase10.cli report \
  --output .dr-phase10/reports/recovery-point.json
