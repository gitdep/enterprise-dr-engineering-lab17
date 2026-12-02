# PostgreSQL Phase 2 – Production Hardening Gap

The local lab teaches mechanics; it is not production DR. Before production use, address all items below.

## Authority and fencing

- Independent quorum/lease or equivalent writer authority.
- Data-plane enforcement of fencing epochs.
- External STONITH/storage/network fencing where applicable.
- Explicit split-brain failure model and partition behavior.
- Operator authorization, dual control and audit evidence.

## Durability and RPO

- Choose async, synchronous, semi-sync or distributed quorum from business RPO.
- Define what `COMMIT` acknowledgement means.
- Define whether a standby must write WAL or replay it before acknowledgement.
- Test loss of primary, standby, network and quorum separately.
- Measure commit latency and throughput under synchronous mode.
- Do not infer RPO from a single sampled lag value.

## WAL, slots and backup

- Independent WAL archive and tested PITR.
- Replication slot monitoring and disk guardrails.
- Capacity model for WAL generation, retention and standby outage.
- Immutable backup and separate security account/project.
- Restore drills and corruption/cyber recovery.
- Backup encryption key and KMS/HSM recovery.

## Security and connectivity

- TLS for replication and client connections.
- Narrow `pg_hba.conf` CIDRs and least-privilege replication user.
- Secrets manager; no credentials in environment or repository.
- Private inter-region network and network ACL review.
- Independent IAM, KMS/HSM and emergency access.

## Application and transaction integrity

- Connection pool draining and reconnect strategy.
- Retry/idempotency for ambiguous commits.
- Payment status inquiry before retrying external side effects.
- Outbox/CDC semantics and event replay validation.
- Ledger invariants and external financial reconciliation.
- Schema migration compatibility across primary and standby.

## Operations

- Alert on sender state, WAL sender saturation, receive/replay lag, slot invalidation, disk usage and recovery conflicts.
- Test promotion, re-seed, reverse replication and failback.
- Capacity-test the DR Region at the business MBCO or full failover target.
- Maintain a tested runbook and named approvers.
- Record actual RTO/RPO and data-integrity evidence after each exercise.
