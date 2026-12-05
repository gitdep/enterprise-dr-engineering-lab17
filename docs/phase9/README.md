# Phase 9 — Production HA Authority & Fencing (Local Lab)

## Purpose

Phase 9 develops the authority and fencing contracts required before any
production DR controller may promote a writer. It follows Phase 8's durable
workflow and recovery model. It does not replace Phase 8 or automatically
invoke Phase 7 infrastructure commands.

## Phase map

| Phase | Local Lab deliverable |
|---|---|
| 9.1 | Authority model, region identity, term, epoch and lease |
| 9.2 | Majority vote contract, voter identity and lease grant rules |
| 9.3 | Durable authority records, monotonic epoch and audit journal |
| 9.4 | Fencing-token generation and stale-token rejection |
| 9.5 | PostgreSQL write-admission SQL contract and protected lab ledger triggers |
| 9.6 | Split-brain and stale-writer reconciliation gates |
| 9.7 | Deterministic authority/fencing failure exercises |

## Run

```bash
python3.12 -m unittest discover -s tests -p 'test_phase9_*.py' -v
python3.12 -m compileall -q scripts/phase9 tests
python3.12 -m scripts.phase9.cli exercise
python3.12 -m scripts.phase9.cli status --db .dr-phase9/authority.db
```

The default voter configuration has three logical voters and a quorum of two.
The exercise suite uses a temporary database unless `--db` is supplied.

## Local Lab architecture

```text
             QuorumAuthorityController
                   /    |    \
              voter-a voter-b voter-c
                   \    |    /
                AuthorityStore
              SQLite WAL + FULL
                     |
              AuthorityLease
           term / epoch / expiry
                     |
              fencing_token
                     |
              WriteAdmissionGate
                     |
       PostgreSQL SQL fence contract
```

All three logical voters are persisted in one local SQLite file on one host.
This tests majority arithmetic, one-vote-per-term, monotonic epochs, lease
expiry, stale-token rejection and append-only audit behavior. It is not a
networked consensus protocol and cannot survive independent host or storage
failure as a quorum system.

## Safety rules

- A lease is granted only with a fresh majority of the configured voter set.
- A voter cannot vote for two candidates in the same term.
- The next lease is denied until the prior lease expires plus the configured
  clock-skew margin.
- Writes are denied before the lease expiry safety margin, not at the final
  timestamp.
- Epoch and fencing token increase monotonically; this lab uses the epoch as
  the numeric fencing token.
- A stale region, epoch or token is rejected.
- Zero or multiple observed writers are a hard failure.
- Missing or ambiguous authority evidence must fail closed.

## PostgreSQL SQL contract

`scripts/phase9/sql/001_writer_fencing.sql` is a separate, opt-in lab migration.
Apply it independently to each PostgreSQL lab database only after the Phase 7
`dr_kafka` tables exist. It adds a protected authority record, principal-to-
token mapping, a trigger function and triggers for the three existing ledger
tables when present. Rerun after creating any previously absent protected table.

The authority adapter must update control tables with a privileged maintenance
principal. Application logins must not be allowed to modify `dr_control`.
The trigger is a lab write-admission contract; privileged PostgreSQL roles can
still bypass or disable it. Production requires hardened role separation,
independent consensus and infrastructure/provider-level fencing.

## Explicit limits

- SQLite voters are not independent voters or independent failure domains.
- There is no real Raft/etcd/Consul/Patroni DCS integration in this phase.
- There is no real STONITH, cloud API fencing, power fencing or network isolation.
- The SQL migration is not automatically applied to either PostgreSQL region.
- No actual PostgreSQL promotion, Kafka switch, Kubernetes mutation or Router
  cutover is performed by the Phase 9 CLI.
- A passing Local Lab exercise is not production HA or split-brain acceptance.
