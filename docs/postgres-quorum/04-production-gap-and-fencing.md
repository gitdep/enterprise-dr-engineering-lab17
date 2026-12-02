# Production Gap Analysis — Phase 3

Phase 3 demonstrates synchronous WAL acknowledgement and a guarded local promotion/failback sequence. It deliberately does not claim to implement production-grade automatic HA.

| Capability | Phase 3 lab | Production requirement |
|---|---|---|
| Sync replication | PostgreSQL native `ANY 1` | Policy chosen from explicit failure model; test commit latency and outage behavior |
| Quorum | PostgreSQL synchronous standby candidate selection | Separate HA authority/leader election quorum, with independent failure domains |
| Fencing | Disable lab app login + local Docker SIGKILL | External STONITH/cloud/hypervisor/storage fencing plus stale-writer rejection |
| Writer ownership | Local evidence file and operator-selected target | Durable leader lease/epoch managed by HA control plane; data-plane enforcement |
| Failover | Manual local promotion | Tested orchestrated workflow with bounded decisions, recovery-point checks and abort path |
| Failback | Manual `pg_rewind`, rewire and cutover | Controlled, audited recovery procedure with backup fallback and business approval |
| Backup/PITR | WAL retention for lab duration | Independent archive, immutable backups, PITR restore tests |
| Security | Local SCRAM password and trust over local socket | TLS, secret manager, least privilege, KMS/HSM, audited break-glass |
| Networking | One Docker bridge | Independent Region/AZ networks, route/DNS and partner connectivity |
| Monitoring | Shell queries to PostgreSQL views | Central monitoring outside either Region, alerting and recovery evidence |
| App safety | Lab app role login gate and SQL idempotency | Every writer, worker, scheduled job and admin path participates in fencing and idempotency |
| Capacity | Three small local containers | Tested full failover capacity and controlled degradation |

## Example production orchestration direction

For PostgreSQL environments that require automated leader management, evaluate a supported HA orchestrator such as Patroni with a properly deployed DCS (for example, etcd/Consul depending on the selected design), or a managed PostgreSQL HA service. Review the orchestrator's synchronous mode, strict-mode behavior, leader race rules, failsafe behavior, watchdog support, member tags, DCS quorum and recovery procedures.

Do not deploy an orchestrator with default settings and assume it meets a financial RPO. The orchestrator's guarantees depend on the selected synchronous mode, number and location of synchronous nodes, DCS quorum, network partition behavior, watchdog/fencing, and application retry semantics.

Patroni documentation explicitly describes `synchronous_mode_strict`: it keeps writes blocked if no eligible synchronous replica is available, but also documents edge cases around cancelled transactions while waiting for replication. Read the current project documentation and test the exact release/configuration before adoption: https://patroni.readthedocs.io/en/latest/replication_modes.html and https://patroni.readthedocs.io/en/latest/dynamic_configuration.html.

## Mandatory production decisions

1. What failures must be tolerated: primary-only failure, primary plus one standby, AZ, Region, shared storage, DCS, or network partition?
2. Does every acknowledged financial commit need one durable remote copy or two? This decides `ANY 1` versus `ANY 2` (or a different distributed database design).
3. Can writes stop when the remote durability requirement cannot be met? Who approves any temporary relaxation?
4. What independent mechanism fences the old primary and all possible writers?
5. How is the most advanced safe standby selected after an abrupt outage when the old primary cannot provide a final WAL watermark?
6. How are clients told whether a timed-out COMMIT succeeded? Is idempotency persisted outside the process?
7. How do payment providers and banks resolve transactions whose responses were lost?
8. What is the fallback if `pg_rewind` cannot find the divergence WAL? Which backup/PITR recovery path is authorized?
9. How are synchronous replication latency, connection pools, lock duration and queueing load tested at peak traffic?
10. How is the DR site kept ready through routine schema, config, credential, OS and major-version changes?

## Non-negotiable boundary

A local `docker compose kill` test proves only that the lab's host can stop a container. It does not prove production fencing. A successful `pg_promote` proves only that PostgreSQL promoted the selected standby. It does not prove the former primary has lost write authority. Production adoption requires independently validated leader election, fencing, RPO selection, data-plane writer enforcement and recovery/failback evidence.
