# Database module contract

Do not implement a generic replication module that hides engine semantics. Create engine-specific submodules and document:

- Commit ACK/durability semantics.
- Sync/async replication and failover behavior.
- Received/persisted/applied positions.
- Promotion and old-primary fencing.
- Quorum/lease or managed-service authority controls.
- PITR/WAL retention and backup isolation.
- Connection, throughput and recovery capacity.
- Transaction/ledger validation and failback support.

Acceptance: production database owner signs off on the exact recovery-point and promotion behavior.
