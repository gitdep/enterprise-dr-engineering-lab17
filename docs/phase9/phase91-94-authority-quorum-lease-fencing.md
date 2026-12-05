# Phase 9.1–9.4 — Authority, Quorum, Lease & Fencing Token

## Authority identity

An authority lease binds one cluster ID, one holder Region, a consensus term,
a monotonically increasing authority epoch, a numeric fencing token, an
issuance time, an expiry time and the voter evidence used to grant it.

The lab models Regions `A` and `B`, three logical voter identities and a
majority threshold of two. Terms identify election rounds. Epochs identify
successive writer-authority grants. This implementation sets
`fencing_token == epoch`, making monotonic rejection easy to inspect.

## Vote contract

Each voter can record only one candidate for a given term. Repeating an
identical vote is idempotent; changing a vote within the same term is denied.
A lease grant requires at least `floor(N/2)+1` unique, configured, fresh votes
for the same candidate and term.

## Lease contract

A write claim is valid only until `expires_at - max_clock_skew_seconds`.
A new lease is not issued until `previous.expires_at +
max_clock_skew_seconds`. The deliberate no-authority interval favors safety
rather than availability. Lease renewal and heartbeat are deferred; this lab
uses a new term and a new epoch for each subsequent grant.

## Fencing contract

Every write claim carries Region, epoch, fencing token and principal. The local
gate compares the claim with the latest durable lease and refuses mismatches,
expired leases and claims inside the skew margin. A newly granted epoch makes
all older claims stale.

## Quorum and split-brain

The test harness denies minority grants and conflicting observations. Because
the logical voters share one SQLite database, these tests validate the
protocol contract only. They do not validate independent failure, network
partitions, clock discipline or Byzantine behavior.
