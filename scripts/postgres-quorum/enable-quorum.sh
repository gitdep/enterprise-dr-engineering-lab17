#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-$(qcurrent_primary)}"
qassert_primary "$service"
case "$service" in
  pg-a) peers='ANY 1 (pg_b, pg_c)';;
  pg-b) peers='ANY 1 (pg_a, pg_c)';;
  pg-c) peers='ANY 1 (pg_a, pg_b)';;
  *) echo "Unknown node ${service}." >&2; exit 90;;
esac

qcompose exec -T "$service" bash -s -- "$peers" <<'REMOTE'
set -euo pipefail
peers="$1"
pgdata="$PGDATA"
include_line="include_if_exists = '${pgdata}/quorum.conf'"
grep -Fq "$include_line" "$pgdata/postgresql.conf" || printf '\n%s\n' "$include_line" >> "$pgdata/postgresql.conf"
printf "synchronous_standby_names = '%s'\n" "$peers" > "$pgdata/quorum.conf"
chmod 0600 "$pgdata/quorum.conf"
pg_ctl -D "$PGDATA" reload
REMOTE

echo "Enabled synchronous quorum policy on ${service}: ${peers}"
