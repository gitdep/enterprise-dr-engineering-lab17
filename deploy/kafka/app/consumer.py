"""At-least-once Kafka consumer with PostgreSQL idempotent effects."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any

import psycopg
from confluent_kafka import Consumer, KafkaError, KafkaException

from app.event_contract import EventContractError, payload_sha256, validate_payment_event
from app.topics import parse_topics


class IdempotencyConflict(RuntimeError):
    """The same idempotency identity was reused with a different payload."""


def persist_idempotently(dsn: str, group_id: str, event: dict[str, Any]) -> bool:
    """Commit the DB effect once; return True for a new effect, False for a duplicate.

    The processed-event row and payment effect share one PostgreSQL transaction.
    Kafka offsets are committed by the caller only after this function returns.
    """
    event = validate_payment_event(event)
    body_hash = payload_sha256(event)
    event_id = event["event_id"]
    idempotency_key = event["idempotency_key"]

    with psycopg.connect(dsn) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO dr_kafka.consumer_delivery_attempts
                    (event_id, idempotency_key, consumer_group)
                VALUES (%s, %s, %s)
                """,
                (event_id, idempotency_key, group_id),
            )

            inserted = connection.execute(
                """
                INSERT INTO dr_kafka.processed_events
                    (event_id, idempotency_key, payload_sha256, event_type)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                RETURNING event_id
                """,
                (event_id, idempotency_key, body_hash, event["event_type"]),
            ).fetchone()

            if inserted is None:
                # processed_events is an append-only idempotency registry. The
                # unique-index conflict above serializes concurrent duplicate inserts;
                # this follow-up READ COMMITTED query needs SELECT only. Avoid FOR
                # UPDATE so the application role does not need UPDATE on this table.
                existing = connection.execute(
                    """
                    SELECT event_id::text, idempotency_key, payload_sha256
                      FROM dr_kafka.processed_events
                     WHERE event_id = %s OR idempotency_key = %s
                    """,
                    (event_id, idempotency_key),
                ).fetchall()
                same_business_request = (
                    len(existing) == 1
                    and existing[0][1] == idempotency_key
                    and existing[0][2] == body_hash
                )
                if not same_business_request:
                    raise IdempotencyConflict(
                        "event_id/idempotency_key already exists with a different payload or identity"
                    )
                return False

            connection.execute(
                """
                INSERT INTO dr_kafka.payment_effects
                    (event_id, idempotency_key, account_id, amount_minor, currency)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    event_id,
                    idempotency_key,
                    event["account_id"],
                    event["amount_minor"],
                    event["currency"],
                ),
            )
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-servers", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka-a:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "dr.events.payments"))
    parser.add_argument("--topics", default=None, help="comma-separated topics for regional takeover; overrides --topic")
    parser.add_argument("--group-id", default=os.getenv("KAFKA_GROUP_ID", "dr-ledger-consumer"))
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    parser.add_argument("--max-messages", type=int, default=0, help="0 means run until interrupted/idle timeout")
    parser.add_argument("--idle-timeout-sec", type=float, default=0, help="exit after this long without a message; 0 disables")
    parser.add_argument("--crash-after-db-commit", action="store_true", help="fault injection: exit before Kafka offset commit after first DB commit")
    parser.add_argument("--poll-timeout-sec", type=float, default=1.0)
    parser.add_argument("--session-timeout-ms", type=int, default=15000, help="Kafka group session timeout; lower values speed up crash-recovery labs")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.database_url:
        raise SystemExit("--database-url or DATABASE_URL is required")
    if args.max_messages < 0 or args.idle_timeout_sec < 0 or args.poll_timeout_sec <= 0 or args.session_timeout_ms < 6000:
        raise SystemExit("invalid message limit or timeout (session timeout must be >= 6000ms)")
    try:
        topics = parse_topics(args.topic, args.topics)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    consumer = Consumer(
        {
            "bootstrap.servers": args.bootstrap_servers,
            "group.id": args.group_id,
            "client.id": f"{args.group_id}-phase5",
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": "earliest",
            "isolation.level": "read_committed",
            "max.poll.interval.ms": 300000,
            "session.timeout.ms": args.session_timeout_ms,
        }
    )
    consumer.subscribe(topics)
    processed_count = 0
    duplicate_count = 0
    total_count = 0
    last_message_at = time.monotonic()
    print(
        f"Consuming {','.join(topics)} from {args.bootstrap_servers} "
        f"as group={args.group_id}; DB commit precedes Kafka offset commit",
        flush=True,
    )

    try:
        while args.max_messages == 0 or total_count < args.max_messages:
            message = consumer.poll(args.poll_timeout_sec)
            now = time.monotonic()
            if message is None:
                if args.idle_timeout_sec and (now - last_message_at) >= args.idle_timeout_sec:
                    break
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                raise KafkaException(message.error())

            last_message_at = now
            try:
                event = json.loads(message.value().decode("utf-8"))
                is_new = persist_idempotently(args.database_url, args.group_id, event)
            except (UnicodeDecodeError, json.JSONDecodeError, EventContractError, IdempotencyConflict):
                # Do not commit the offset for poison/conflicting records. A production
                # deployment must route these to a governed DLQ after bounded retries.
                raise

            total_count += 1
            if is_new:
                processed_count += 1
                outcome = "APPLIED"
            else:
                duplicate_count += 1
                outcome = "DUPLICATE_NOOP"
            print(
                f"{outcome} topic={message.topic()} partition={message.partition()} "
                f"offset={message.offset()} event_id={event['event_id']} "
                f"idempotency_key={event['idempotency_key']}",
                flush=True,
            )

            if args.crash_after_db_commit and total_count == 1:
                print("FAULT_INJECTION: abrupt process exit after PostgreSQL commit, before Kafka offset commit", flush=True)
                # os._exit deliberately bypasses finally/Consumer.close(), matching
                # a process crash more closely than a graceful group leave. Kafka
                # must reassign the partition after the session timeout expires.
                os._exit(86)

            # The only safe order for this DB sink: transaction committed above,
            # now acknowledge the consumed Kafka record synchronously.
            consumer.commit(message=message, asynchronous=False)
    finally:
        consumer.close()

    print(
        f"Consumer stopped: delivered={total_count} applied={processed_count} "
        f"duplicate_noop={duplicate_count}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KafkaException, psycopg.Error, EventContractError, IdempotencyConflict) as exc:
        print(f"Consumer failed; offset was not committed for the failing record: {exc}", file=sys.stderr)
        raise SystemExit(1)
