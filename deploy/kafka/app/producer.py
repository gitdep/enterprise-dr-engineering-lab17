"""Idempotent Kafka producer for payment events."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from uuid import uuid4

from confluent_kafka import KafkaException, Producer

from app.event_contract import make_payment_event, mark_probe_event


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-servers", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka-a:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "dr.events.payments"))
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--account-id", default="alice")
    parser.add_argument("--amount-minor", type=int, default=12500)
    parser.add_argument("--currency", default="VND")
    parser.add_argument("--idempotency-key", default=None, help="reusing a key intentionally exercises application-level dedupe")
    parser.add_argument("--idempotency-key-prefix", default=None, help="generate a distinct key as PREFIX-<index> for each event")
    parser.add_argument("--run-id", default=None, help="optional run marker for replication/failback snapshot comparison")
    parser.add_argument("--delivery-timeout-sec", type=float, default=30.0)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.count < 1:
        raise SystemExit("--count must be >= 1")
    if args.idempotency_key and args.count != 1:
        raise SystemExit("--idempotency-key requires --count 1; reuse the key only for the same business request")
    if args.idempotency_key and args.idempotency_key_prefix:
        raise SystemExit("--idempotency-key and --idempotency-key-prefix are mutually exclusive")
    if args.idempotency_key_prefix is not None and (not args.idempotency_key_prefix.strip() or len(args.idempotency_key_prefix) > 240):
        raise SystemExit("--idempotency-key-prefix must be 1-240 non-blank characters")
    if args.delivery_timeout_sec <= 0:
        raise SystemExit("--delivery-timeout-sec must be > 0")

    delivered: list[tuple[str, int]] = []
    failures: list[str] = []

    def on_delivery(error, message) -> None:
        if error is not None:
            failures.append(str(error))
        else:
            delivered.append((message.key().decode("utf-8"), message.offset()))

    producer = Producer(
        {
            "bootstrap.servers": args.bootstrap_servers,
            "client.id": "dr-payment-producer",
            "enable.idempotence": True,
            "acks": "all",
            "retries": 2147483647,
            "max.in.flight.requests.per.connection": 5,
            "compression.type": "zstd",
            "delivery.timeout.ms": int(args.delivery_timeout_sec * 1000),
        }
    )

    for index in range(args.count):
        event = make_payment_event(
            event_id=str(uuid4()),
            idempotency_key=(
                args.idempotency_key
                or (f"{args.idempotency_key_prefix}-{index}" if args.idempotency_key_prefix else f"p5-{int(time.time() * 1000)}-{index}")
            ),
            account_id=args.account_id,
            amount_minor=args.amount_minor,
            currency=args.currency,
        )
        if args.run_id:
            event = mark_probe_event(event, args.run_id, index)
        producer.produce(
            args.topic,
            key=args.account_id.encode("utf-8"),
            value=json.dumps(event, separators=(",", ":")).encode("utf-8"),
            headers=[("event_id", event["event_id"].encode("utf-8")), ("idempotency_key", event["idempotency_key"].encode("utf-8"))],
            on_delivery=on_delivery,
        )
        producer.poll(0)

    remaining = producer.flush(args.delivery_timeout_sec)
    if remaining:
        failures.append(f"{remaining} message(s) still queued after delivery timeout")
    if failures:
        for failure in failures:
            print(f"DELIVERY_ERROR: {failure}", file=sys.stderr)
        return 1

    print(f"Produced {len(delivered)} event(s) to {args.bootstrap_servers}/{args.topic}")
    for key, offset in delivered:
        print(f"  key={key} offset={offset}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KafkaException as exc:
        print(f"Kafka producer error: {exc}", file=sys.stderr)
        raise SystemExit(1)
