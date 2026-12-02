#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env

cat <<'BANNER'
DESTRUCTIVE: Phase 4 lifecycle test resets ONLY the named local Patroni/etcd lab volumes.
Never run this against production or any non-disposable environment.
BANNER
p4_compose down -v --remove-orphans
p4_compose up -d --build

wait_http() {
  local url="$1"; local seconds="${2:-180}"; local deadline=$((SECONDS + seconds))
  until curl -fsS --max-time 2 "$url" >/dev/null 2>&1; do
    if (( SECONDS >= deadline )); then echo "TIMEOUT waiting for ${url}" >&2; return 1; fi
    sleep 2
  done
}

wait_leader() {
  local deadline=$((SECONDS + 180))
  while (( SECONDS < deadline )); do
    for item in "patroni-a:18008" "patroni-b:18009" "patroni-c:18010"; do
      local port="${item##*:}"
      if curl -fsS --max-time 2 "http://127.0.0.1:${port}/primary" >/dev/null 2>&1; then
        echo "${item%%:*}"; return 0
      fi
    done
    sleep 2
  done
  echo "No Patroni primary elected within timeout" >&2
  return 1
}

wait_http http://127.0.0.1:18404/stats 180
leader="$(wait_leader)"
echo "Initial Patroni leader: ${leader}"

# Wait until the other two members have joined as replicas before strict sync.
deadline=$((SECONDS + 180))
while (( SECONDS < deadline )); do
  replicas=0
  for item in "patroni-a:18008" "patroni-b:18009" "patroni-c:18010"; do
    node="${item%%:*}"; port="${item##*:}"
    [[ "$node" == "$leader" ]] && continue
    if curl -fsS --max-time 2 "http://127.0.0.1:${port}/replica" >/dev/null 2>&1; then
      replicas=$((replicas + 1))
    fi
  done
  (( replicas == 2 )) && break
  sleep 2
done
(( replicas == 2 )) || { echo "Two replicas did not join the initial leader" >&2; exit 1; }
echo "All three Patroni members are present; enabling synchronous quorum policy."
bash "${P4_ROOT}/scripts/patroni/enable-sync-policy.sh"

# Verify etcd quorum survives one member loss (2 of 3 remain).
echo "[1/4] Stop one etcd member; verify the remaining two retain quorum."
p4_compose stop etcd-b >/dev/null
p4_compose exec -T etcd-a /usr/local/bin/etcdctl --endpoints=http://etcd-a:2379,http://etcd-c:2379 endpoint health
p4_compose start etcd-b >/dev/null
sleep 5

# Insert through HAProxy so the application uses a stable read/write endpoint.
echo "[2/4] Write a financial ledger transaction through HAProxy before failure."
client="patroni-a"
[[ "$leader" == "$client" ]] && client="patroni-b"
[[ "$leader" == "$client" ]] && client="patroni-c"
marker="phase4-before-failover-$(date -u +%s)"
p4_compose exec -T -e "PGPASSWORD=${PATRONI_APP_PASSWORD}" "$client" \
  psql -X -h haproxy -p 5432 -U dr_app -d dr_lab -v ON_ERROR_STOP=1 \
  -v key="${marker}" -v from_account=alice -v to_account=merchant -v amount_minor=12500 \
  -f /opt/dr-lab/sql/write-transfer.sql

# Kill the active leader container; Patroni should elect an eligible synchronous replica.
echo "[3/4] Abruptly stop current primary ${leader}; wait for automatic failover."
p4_compose kill "$leader" >/dev/null
new_leader=""
deadline=$((SECONDS + 150))
while (( SECONDS < deadline )); do
  for item in "patroni-a:18008" "patroni-b:18009" "patroni-c:18010"; do
    node="${item%%:*}"; port="${item##*:}"
    [[ "$node" == "$leader" ]] && continue
    if curl -fsS --max-time 2 "http://127.0.0.1:${port}/primary" >/dev/null 2>&1; then
      new_leader="$node"; break 2
    fi
  done
  sleep 2
done
[[ -n "$new_leader" ]] || { echo "Automatic failover did not elect a new leader" >&2; exit 1; }
echo "Automatic failover succeeded: ${leader} -> ${new_leader}"

# Rejoin the old leader and wait for it to follow the new timeline.
echo "[4/4] Restart former primary and verify it rejoins as a replica."
p4_compose start "$leader" >/dev/null
old_port="18008"
case "$leader" in patroni-a) old_port=18008;; patroni-b) old_port=18009;; patroni-c) old_port=18010;; esac
wait_http "http://127.0.0.1:${old_port}/replica" 180

# Verify application writes still route through HAProxy to the elected primary.
client="$leader"
[[ "$client" == "$new_leader" ]] && client="patroni-a"
[[ "$client" == "$new_leader" ]] && client="patroni-b"
[[ "$client" == "$new_leader" ]] && client="patroni-c"
marker="phase4-after-failover-$(date -u +%s)"
p4_compose exec -T -e "PGPASSWORD=${PATRONI_APP_PASSWORD}" "$client" \
  psql -X -h haproxy -p 5432 -U dr_app -d dr_lab -v ON_ERROR_STOP=1 \
  -v key="${marker}" -v from_account=alice -v to_account=merchant -v amount_minor=12500 \
  -f /opt/dr-lab/sql/write-transfer.sql

p4_compose exec -T -e "PGPASSWORD=${PATRONI_APP_PASSWORD}" "$client" \
  psql -X -h haproxy -p 5432 -U dr_app -d dr_lab -v ON_ERROR_STOP=1 \
  -f /opt/dr-lab/sql/ledger-validation.sql

echo "PASS: etcd tolerates one member loss, Patroni automatically fails over, old primary rejoins, HAProxy routes writes, and the double-entry ledger remains balanced."
echo "NOTE: This is a single-host Docker lab. It does not validate independent host fencing, multi-AZ quorum, or production split-brain safety."
