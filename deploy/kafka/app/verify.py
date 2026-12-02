"""Report durable effects, dedupe outcomes and event delivery attempts."""

from __future__ import annotations

import argparse
import os

import psycopg


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("--database-url or DATABASE_URL is required")

    with psycopg.connect(args.database_url) as connection:
        processed = connection.execute("SELECT COUNT(*) FROM dr_kafka.processed_events").fetchone()[0]
        effects = connection.execute("SELECT COUNT(*) FROM dr_kafka.payment_effects").fetchone()[0]
        attempts = connection.execute("SELECT COUNT(*) FROM dr_kafka.consumer_delivery_attempts").fetchone()[0]
        duplicates = max(attempts - processed, 0)
        mismatch = connection.execute(
            """
            SELECT COUNT(*)
              FROM dr_kafka.processed_events p
              LEFT JOIN dr_kafka.payment_effects e USING (idempotency_key)
             WHERE e.idempotency_key IS NULL
            """
        ).fetchone()[0]
        print(f"processed_events={processed}")
        print(f"payment_effects={effects}")
        print(f"delivery_attempts={attempts}")
        print(f"duplicate_noop_attempts={duplicates}")
        print(f"processed_without_effect={mismatch}")
        if effects != processed or mismatch != 0:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
