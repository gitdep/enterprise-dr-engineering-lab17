assert_primary pg-a
assert_standby pg-b

streaming="$(psql_service pg-a -Atqc \
  "SELECT count(*) FROM pg_stat_replication WHERE state='streaming'")"

echo "Streaming replicas: $streaming"

[[ "$streaming" == "1" ]] || {
  echo "ABORT: expected exactly one streaming standby."
  exit 1
}
