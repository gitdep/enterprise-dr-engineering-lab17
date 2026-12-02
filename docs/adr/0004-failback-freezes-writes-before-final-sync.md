# ADR-0004: Freeze writes before final failback synchronization

- Status: Accepted
- Context: The lab needs a simple, auditable final consistency barrier before writer transfer.
- Decision: `failback-prepare` freezes writes, replicates from current DR primary to recovered target, and validates sequence/hash/balances. `failback-cutover` transfers writer authority only after validation.
- Consequences: This makes the final cutover safe and understandable in a local simulation but introduces downtime during the freeze. Production may use online catch-up followed by a short write-quiesce barrier, depending on database engine and business RTO.
