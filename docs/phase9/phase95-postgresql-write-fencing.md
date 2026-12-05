# Phase 9.5 — PostgreSQL Write Fencing Contract

The opt-in SQL migration creates `dr_control.authority_state` and
`dr_control.writer_principals`. The first stores the currently active Region,
epoch, fencing token and lease expiry. The second maps a database login role
to exactly one Region/epoch/token grant.

A trigger checks `session_user` against the principal registry and compares its
registered Region/epoch/token with the active authority row. Writes are denied
when the principal is unknown or disabled, the token is stale, the authority
record is missing, or the lease enters its clock-skew safety margin.

The migration attaches the trigger to `dr_kafka.processed_events`,
`dr_kafka.payment_effects` and `dr_kafka.consumer_delivery_attempts` when those
tables exist. The migration does not create or alter the business tables.

Before using the SQL contract in the lab:

1. Confirm the target database and Region out-of-band.
2. Confirm the Phase 7 `dr_kafka` schema and protected tables exist.
3. Apply the SQL independently to the intended database.
4. Inspect trigger coverage using the verification query at the end of the SQL.
5. Use a privileged maintenance identity to update authority and writer-principal
   rows; do not grant these privileges to application logins.
6. Test current-token success, expired lease denial and stale-token denial in a
   disposable database before relying on the guard.

This SQL is not applied by `scripts.phase9.cli`. It is a local integration
contract. A PostgreSQL superuser or sufficiently privileged owner can modify
control state or disable triggers; production requires stronger separation,
independent authority, secure credential delivery and provider fencing.
