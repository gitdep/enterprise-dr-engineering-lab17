#!/usr/bin/env bash
set -Eeuo pipefail

# pg_rewind requires wal_log_hints=on or data checksums enabled at initdb.
# Keep these in postgresql.conf (not only as Docker command-line -c flags) so
# pg_rewind can inspect the target cluster's persisted configuration.
cat >> "${PGDATA}/postgresql.conf" <<'CONF'

# DR Lab: required prerequisites for pg_rewind exercises.
wal_log_hints = on
full_page_writes = on
CONF
