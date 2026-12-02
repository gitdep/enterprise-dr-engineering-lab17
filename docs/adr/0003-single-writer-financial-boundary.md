# ADR-0003: Single writer per financial consistency boundary

- Status: Accepted
- Context: Multi-writer behavior is unsafe unless the data model and consistency protocol explicitly support it.
- Decision: The lab permits writes only in one active Region under one writer epoch.
- Consequences: This models a conservative pattern. Production may use consensus-backed multi-region transactions or partitioned writer ownership, but must demonstrate split-brain prevention, stale-writer rejection and financial invariants.
