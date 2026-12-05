# Phase 9.6–9.7 — Authority Reconciliation & Failure Exercises

The deterministic suite covers:

- majority lease grant and minority rejection;
- old-lease protection and clock-skew hold-down;
- one vote per voter per term;
- current token admission and stale-token rejection;
- expiry safety margin;
- conflicting observed writers;
- durable epoch and append-only journal reload;
- SQLite integrity after reopen.

The CLI reports each scenario and an explicit limitations array. It does not
start or stop Docker, Kind, PostgreSQL, Kafka, MirrorMaker 2 or the Router.

A later production transformation must replace the local voter simulator with
an independently deployed consensus/quorum system, prove that old writers are
physically or logically fenced, and demonstrate partition/recovery behavior
across independent failure domains.
