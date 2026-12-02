#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
target="${1:?usage: rewire-standby.sh <standby> <current-primary> <slot-name>}"
source="${2:?usage: rewire-standby.sh <standby> <current-primary> <slot-name>}"
slot="${3:?usage: rewire-standby.sh <standby> <current-primary> <slot-name>}"
[[ "$slot" =~ ^[a-zA-Z_][a-zA-Z0-9_]{0,62}$ ]] || {
  echo "ERROR: slot name must be a simple PostgreSQL identifier (1–63 characters)." >&2
  exit 49
}
qassert_primary "$source"
qassert_standby "$target"

case "$target" in pg-a) app_name=pg_a;; pg-b) app_name=pg_b;; pg-c) app_name=pg_c;; *) echo "Invalid target ${target}" >&2; exit 50;; esac

# Creating a physical slot is a small local administrative change. During the
# first seconds after promotion, no synchronous peer may be connected yet.
slot_state="$(qpsql_admin "$source" -Atqc "SELECT CASE WHEN active THEN 'active' ELSE 'inactive' END FROM pg_replication_slots WHERE slot_name='${slot}'")"
if [[ "$slot_state" == "active" ]]; then
  echo "ERROR: slot ${slot} is already active on ${source}." >&2
  exit 51
elif [[ "$slot_state" == "inactive" ]]; then
  qpsql_admin "$source" -c "BEGIN; SET LOCAL synchronous_commit=local; SELECT pg_drop_replication_slot('${slot}'); COMMIT;" >/dev/null
fi
qpsql_admin "$source" -c "BEGIN; SET LOCAL synchronous_commit=local; SELECT pg_create_physical_replication_slot('${slot}'); COMMIT;" >/dev/null

qcompose exec -T "$target" bash -s -- "$source" "$app_name" "$slot" <<'REMOTE'
set -euo pipefail
upstream="$1"
app="$2"
slot="$3"
pgdata="$PGDATA"
escaped_password="$(printf '%s' "$REPLICATION_PASSWORD" | sed 's/\\/\\\\/g; s/:/\\:/g')"
if ! grep -q "^${upstream}:5432:" "$pgdata/.pgpass" 2>/dev/null; then
  printf '%s:5432:*:%s:%s\n' "$upstream" "$REPLICATION_USER" "$escaped_password" >> "$pgdata/.pgpass"
fi
chmod 0600 "$pgdata/.pgpass"
tmp="$pgdata/postgresql.auto.conf.tmp"
grep -vE '^[[:space:]]*(primary_conninfo|primary_slot_name)[[:space:]]*=' "$pgdata/postgresql.auto.conf" > "$tmp" || true
mv "$tmp" "$pgdata/postgresql.auto.conf"
printf "primary_conninfo = 'host=%s port=5432 user=%s application_name=%s passfile=%s sslmode=disable'\n" "$upstream" "$REPLICATION_USER" "$app" "$pgdata/.pgpass" >> "$pgdata/postgresql.auto.conf"
printf "primary_slot_name = '%s'\n" "$slot" >> "$pgdata/postgresql.auto.conf"
printf "recovery_target_timeline = 'latest'\n" >> "$pgdata/postgresql.auto.conf"
REMOTE

qcompose exec -T "$target" bash -ec 'pg_ctl -D "$PGDATA" reload'
for attempt in $(seq 1 120); do
  sender_count="$(qpsql_admin "$source" -Atqc "SELECT COUNT(*) FROM pg_stat_replication WHERE application_name='${app_name}' AND state='streaming' AND sync_state='quorum'")"
  if [[ "$sender_count" == "1" ]]; then
    echo "${target} is now a streaming quorum candidate of ${source}."
    exit 0
  fi
  sleep 1
done

echo "ERROR: ${target} did not become a synchronous quorum standby of ${source}." >&2
qpsql_admin "$source" -c "SELECT application_name,state,sync_state,sent_lsn,flush_lsn,replay_lsn FROM pg_stat_replication;" >&2 || true
qcompose logs --tail=100 "$target" >&2 || true
exit 52
