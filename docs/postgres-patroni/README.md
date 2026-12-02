# Phase 4 – Patroni + etcd DCS + Automated Failover

Phase 4 adds an independent PostgreSQL HA orchestration topology alongside Phases 1–3. It uses PostgreSQL 18.7, Patroni 4.1.5, etcd 3.5.21 (three members), and HAProxy 3.2.4. It does not replace the Phase 3 native PostgreSQL quorum lab; it adds a controller and distributed leader authority above PostgreSQL.

## 1. Architecture

```text
Application / psql client
        |
        v
HAProxy :15433 (host) -> :5432 (container)
  checks Patroni REST /primary on :8008
        |
        +------------------+------------------+
        |                  |                  |
   Patroni A           Patroni B           Patroni C
   PostgreSQL 18.7     PostgreSQL 18.7     PostgreSQL 18.7
        |                  |                  |
        +------------------+------------------+
                           |
                    etcd v3 DCS (3 members)
                    leader lock + cluster state
```

Each PostgreSQL node runs a Patroni agent. Patroni monitors PostgreSQL, publishes member state, maintains the leader lock in etcd, manages streaming replication and runs automatic leader election when the lock expires. The first node to bootstrap is normally the initial leader; the actual leader must always be discovered from Patroni, never assumed from the node name.

## 2. Important distinction: two different quorum mechanisms

- **etcd quorum:** 3 etcd members require 2 members for consensus and availability of DCS writes/leader-lock updates.
- **PostgreSQL synchronous replication:** Patroni configures `synchronous_mode: quorum`, `synchronous_mode_strict: true`, and `synchronous_node_count: 1`. A write commit waits for an eligible synchronous replica acknowledgement. This is a separate data-durability mechanism.

The lab bootstraps the database and its schema with asynchronous replication first, so the post-bootstrap callback cannot deadlock waiting for a standby that has not yet been created. After all three PostgreSQL members are streaming, `make p4-enable-sync` applies the durable-write policy dynamically through `patronictl`: `synchronous_mode=quorum`, `synchronous_mode_strict=true`, and `synchronous_node_count=1`. The lab also sets `primary_start_timeout: 0` so a detected PostgreSQL process crash can enter the leader-race path without the default primary restart grace period; this is a deliberate test-latency choice, not a universal production recommendation. The lifecycle test does this before injecting failures. Strict mode can block writes if no eligible synchronous standby is available. That is an availability trade-off, not a free guarantee of zero data loss under every failure mode. Read Patroni's replication-mode documentation before changing these settings.

## 3. Version and runtime

- PostgreSQL: 18.7 (Debian Bookworm image)
- Patroni: 4.1.5 (pinned in the image build)
- etcd: 3.5.21 (three-member DCS)
- HAProxy: 3.2.4-alpine
- Runtime: Docker Compose on a developer workstation

The current environment used to author this phase does not include Docker. YAML and shell syntax checks can be run here, but the Docker lifecycle must be executed on the user's Docker Desktop host before treating it as runtime-verified.

## 4. Start and inspect

From repository root:

```bash
make p4-up
make p4-status
make p4-enable-sync  # after all three nodes are healthy replicas/leader
```

On first start, `deploy/patroni/.env` is created from `.env.example`. Replace its local-only passwords before use. Do not reuse these credentials elsewhere.

Endpoints:

- HAProxy read/write PostgreSQL endpoint: `localhost:15433`
- Patroni REST API: `localhost:18008`, `localhost:18009`, `localhost:18010`
- HAProxy stats: `http://localhost:18404/stats`

Useful API checks:

```bash
curl -i http://127.0.0.1:18008/health
curl -i http://127.0.0.1:18008/primary
curl -i http://127.0.0.1:18009/replica
```

`/primary` returns success only on the current primary; `/replica` returns success on a running replica. Do not hardcode Patroni A as primary after failover.

## 5. Write through the stable HAProxy endpoint

```bash
make p4-write P4_CLIENT_NODE=patroni-a P4_MARKER=phase4-first-payment
make p4-validate
```

The command connects from a Patroni container to HAProxy and writes a double-entry financial transfer through HAProxy using the shared PostgreSQL ledger SQL. The idempotency key is the marker value. This tests routing to the current primary without requiring the application to know which PostgreSQL node is leader.

## 6. Automated lifecycle test

```bash
make p4-test
```

This command is destructive to the Phase 4 lab only. It removes the named Phase 4 Docker volumes, bootstraps a fresh etcd/Patroni topology, then:

1. Waits for a Patroni leader, two replicas and HAProxy.
2. Enables synchronous quorum mode after bootstrap.
3. Stops one etcd member and verifies the remaining two retain DCS quorum; restarts it.
4. Writes a double-entry ledger transaction through HAProxy.
5. Abruptly kills the current primary container.
6. Waits for Patroni to elect/promote an eligible synchronous standby.
7. Restarts the former primary and waits for it to rejoin as a replica.
8. Writes another double-entry transaction through HAProxy, validates debit/credit totals and verifies the stable endpoint remains usable.

Expected terminal line:

```text
PASS: etcd tolerates one member loss, Patroni automatically fails over,
old primary rejoins, and HAProxy routes writes.
```

## 7. Controlled switchover / failback

A healthy-cluster planned role change is a **switchover**, not a failover. Discover the current leader and a healthy synchronous candidate first:

```bash
make p4-status
```

Then execute from any running Patroni node, substituting the actual current leader and candidate names:

```bash
docker compose --env-file deploy/patroni/.env \
  -f deploy/patroni/compose.yaml exec patroni-a \
  patronictl -c /run/patroni/patroni.yml switchover dr-patroni-lab \
  --leader patroni-a --candidate patroni-b --force
```

Do not copy the example leader/candidate names blindly. The command must use the actual leader and an eligible synchronous standby. After switchover, verify that HAProxy routes writes to the new primary and that the former primary is a replica.

This is the Phase 4 **failback** operation: Patroni does not automatically move leadership back to the original node after recovery. The old primary first rejoins as a replica; the operator then chooses whether and when to perform a planned switchover. Automatic failover and controlled failback are intentionally separate decisions.

Equivalent Make target (after discovering the live topology):

```bash
make p4-switchover P4_LEADER=patroni-b P4_CANDIDATE=patroni-a P4_RUNNER=patroni-c
```

## 8. Safety boundaries and production gaps

This is a local engineering lab, not production HA. All six services run on one Docker host and one Docker network. Three etcd containers on one host do not provide independent fault domains. `watchdog.mode` is disabled because the workstation does not provide a configured hardware/software watchdog device. Therefore this lab does not prove independent STONITH, host fencing, storage fencing, or safety under arbitrary network partitions.

Before production use, design and test:

- etcd members across independent failure domains, with TLS, authentication, backups and restore procedures;
- Patroni REST API protection and DCS access control;
- independent fencing/watchdog or cloud/storage fencing appropriate to the failure model;
- TLS for PostgreSQL, replication, DCS and application connections;
- secrets management and rotation (not `.env` files);
- HAProxy redundancy or a managed service-discovery/load-balancing layer;
- cross-AZ/region network latency and synchronous replication placement;
- application retry semantics, connection draining, transaction outcome ambiguity and payment reconciliation;
- backup/PITR/cyber recovery, monitoring, alerting, runbooks, capacity and regular failover/failback drills.

Never run the lab's destructive reset/test commands against a production or non-disposable Docker context.

## 9. Upstream references

- Patroni 4.1.5 documentation: https://patroni.readthedocs.io/en/latest/
- Patroni replication modes and quorum semantics: https://patroni.readthedocs.io/en/latest/replication_modes.html
- Patroni dynamic configuration: https://patroni.readthedocs.io/en/latest/dynamic_configuration.html
- Patroni `patronictl` switchover/edit-config: https://patroni.readthedocs.io/en/latest/patronictl.html
- etcd v3.5 installation and container cluster guide: https://etcd.io/docs/v3.5/install/ and https://etcd.io/docs/v3.5/op-guide/container/
