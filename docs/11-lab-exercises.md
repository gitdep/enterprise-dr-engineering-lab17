# 11 – Lab Exercises

Complete in sequence. Keep each exercise workspace disposable.

## Exercise 1 – Baseline and transfer

1. Initialize lab.
2. Create a transfer from Alice to Bob.
3. Inspect transaction and ledger entries.
4. Validate double-entry and hash chain.

Expected: one transaction, two ledger entries, debits equal credits.

## Exercise 2 – Replication and zero-gap failover

1. Replicate A→B.
2. Compare watermarks and balances.
3. Mark A down.
4. Promote B with zero transaction gap.
5. Attempt a write through stale Region A and stale epoch.

Expected: B becomes writer; stale writer attempts are rejected.

## Exercise 3 – RPO gate

1. Reset a fresh lab.
2. Write a transaction to A but do not replicate.
3. Mark A down.
4. Attempt failover with RPO gap 0.
5. Observe refusal.
6. In this disposable lab, explicitly demonstrate the data-loss override.

Expected: promotion blocked until explicit override; target reports one missing transaction.

## Exercise 4 – Failback

1. Continue transactions in B after failover.
2. Bring A back as non-writer.
3. Run failback prepare.
4. Verify writes are frozen.
5. Verify reverse replication and hash/balance equality.
6. Cut over writer to A.
7. Write a new transaction in A and validate.

Expected: epoch increments; A becomes writer; both regions have matching journal through cutover.

## Exercise 5 – Failback abort

1. Prepare failback.
2. Abort before cutover.
3. Verify B resumes as writer.

Expected: no writer transfer occurred and B remains authoritative.

## Exercise 6 – Extend the model

Suggested additions:

- A third isolated backup region and PITR restore workflow.
- Explicit transaction states for PENDING/UNKNOWN/SUCCEEDED/FAILED.
- A payment-provider simulator with delayed/duplicate callbacks.
- Kafka event IDs and consumer offsets.
- Fencing token persisted and checked by each data-plane write.
- Concurrency tests and process crash injection.
- PostgreSQL-backed adapter and engine-specific replication.
