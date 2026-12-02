from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import __version__
from .control import initialize_lab, load_control
from .operations import (
    failback_abort,
    failback_cutover,
    failback_prepare,
    failover,
    set_region_availability,
    status,
)
from .store import DRLabError, backup_region, connect, create_transfer, replicate, validate_region


def money_to_minor(value: str) -> int:
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Amount must be a decimal such as 12.34") from exc
    if amount <= 0 or amount.as_tuple().exponent < -2:
        raise argparse.ArgumentTypeError("Amount must be positive and have at most 2 decimal places")
    return int(amount * 100)


def print_json(value) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dr-lab",
        description="Local educational simulator for fintech DR, failover and failback.",
    )
    p.add_argument(
        "--home", type=Path,
        default=Path(os.environ.get("DR_LAB_HOME", ".dr-lab")),
        help="Lab workspace directory (default: .dr-lab or DR_LAB_HOME)",
    )
    p.add_argument("--version", action="version", version=f"dr-lab {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Initialize two local Region databases and control state")
    init.add_argument("--reset", action="store_true", help="DESTROYS this local lab workspace and recreates it")

    sub.add_parser("status", help="Show current writer, epochs, regional watermarks and balances")

    write = sub.add_parser("transfer", help="Create a balanced, idempotent ledger transfer in the active Region")
    write.add_argument("--from-account", default="alice")
    write.add_argument("--to-account", default="bob")
    write.add_argument("--amount", required=True, type=money_to_minor, help="Amount in currency units, e.g. 12.34")
    write.add_argument("--key", required=True, help="Client idempotency key")
    write.add_argument("--tx-id", default=None)
    write.add_argument("--region", default=None, help="Optional explicit region to test stale-writer rejection")
    write.add_argument("--epoch", type=int, default=None, help="Optional expected writer epoch")

    rep = sub.add_parser("replicate", help="Replicate ledger events between the two local Regions")
    rep.add_argument("--source", required=True, choices=["A", "B"])
    rep.add_argument("--target", required=True, choices=["A", "B"])

    down = sub.add_parser("region-down", help="Simulate a Region outage")
    down.add_argument("region", choices=["A", "B"])
    up = sub.add_parser("region-up", help="Simulate Region recovery; does not grant writer authority")
    up.add_argument("region", choices=["A", "B"])

    fo = sub.add_parser("failover", help="Promote standby after source outage and RPO gate")
    fo.add_argument("--target", required=True, choices=["A", "B"])
    fo.add_argument("--max-rpo-transactions", type=int, default=0)
    fo.add_argument("--accept-data-loss", action="store_true")
    fo.add_argument("--confirm-data-loss", default=None)

    fb = sub.add_parser("failback-prepare", help="Freeze writes, reverse-replicate and validate target")
    fb.add_argument("--target", required=True, choices=["A", "B"])
    sub.add_parser("failback-cutover", help="Transfer writer authority after failback validation")
    sub.add_parser("failback-abort", help="Abort pre-cutover failback and resume current DR primary")

    validate = sub.add_parser("validate", help="Validate a region's hash chain and double-entry ledger")
    validate.add_argument("--region", choices=["A", "B"], required=True)

    compare = sub.add_parser("compare", help="Compare transaction watermarks, hash chain and balances")
    compare.add_argument("--left", choices=["A", "B"], default="A")
    compare.add_argument("--right", choices=["A", "B"], default="B")

    show = sub.add_parser("transactions", help="List recent transactions in a Region")
    show.add_argument("--region", choices=["A", "B"], required=True)
    show.add_argument("--limit", type=int, default=20)

    backup = sub.add_parser("backup", help="Create a local SQLite snapshot (not an immutable backup service)")
    backup.add_argument("--region", choices=["A", "B"], required=True)
    backup.add_argument("--output", type=Path, required=True)

    hist = sub.add_parser("history", help="Show lab control-plane history")

    demo = sub.add_parser("demo", help="Run a complete safe local failover + failback demonstration")
    demo.add_argument("--reset", action="store_true", help="Reset demo workspace before running")

    return p


def run_demo(home: Path, reset: bool) -> None:
    if not (home / "control.json").exists() or reset:
        initialize_lab(home, reset=reset)
    print("\n[1] Initial status")
    print_json(status(home))
    control = load_control(home)
    epoch = control["epoch"]
    print("\n[2] Create a transfer in Region A")
    print_json(create_transfer(home, "A", epoch, str(uuid.uuid4()), "demo-001", "alice", "bob", 12500))
    print("\n[3] Replicate A -> B")
    print({"copied": replicate(home, "A", "B")})
    print("\n[4] Simulate Region A outage")
    set_region_availability(home, "A", False)
    print("\n[5] Fail over to B (zero transaction gap required)")
    print_json(failover(home, "B", max_rpo_transactions=0))
    control = load_control(home)
    print("\n[6] Create a transfer in Region B")
    print_json(create_transfer(home, "B", control["epoch"], str(uuid.uuid4()), "demo-002", "alice", "merchant", 2500))
    print("\n[7] Recover old Region A as standby")
    set_region_availability(home, "A", True)
    print("\n[8] Prepare failback B -> A (writes freeze during final sync)")
    print_json(failback_prepare(home, "A"))
    print("\n[9] Cut over writer authority to A")
    print_json(failback_cutover(home))
    print("\n[10] Validate both regions")
    print_json({"A": validate_region(home, "A"), "B": validate_region(home, "B")})
    print("\n[11] Final status")
    print_json(status(home))


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    home = args.home.resolve()
    try:
        if args.command == "init":
            initialize_lab(home, reset=args.reset)
            print(f"Initialized DR Lab at {home}")
        elif args.command == "status":
            print_json(status(home))
        elif args.command == "transfer":
            control = load_control(home)
            region = args.region or control["active_region"]
            epoch = args.epoch if args.epoch is not None else control["epoch"]
            result = create_transfer(
                home, region, epoch, args.tx_id or str(uuid.uuid4()), args.key,
                args.from_account, args.to_account, args.amount,
            )
            print_json(result)
        elif args.command == "replicate":
            print_json({"source": args.source, "target": args.target, "transactions_copied": replicate(home, args.source, args.target)})
        elif args.command == "region-down":
            print_json(set_region_availability(home, args.region, False))
        elif args.command == "region-up":
            print_json(set_region_availability(home, args.region, True))
        elif args.command == "failover":
            print_json(failover(home, args.target, args.max_rpo_transactions, args.accept_data_loss, args.confirm_data_loss))
        elif args.command == "failback-prepare":
            print_json(failback_prepare(home, args.target))
        elif args.command == "failback-cutover":
            print_json(failback_cutover(home))
        elif args.command == "failback-abort":
            print_json(failback_abort(home))
        elif args.command == "validate":
            print_json(validate_region(home, args.region))
        elif args.command == "compare":
            left = validate_region(home, args.left)
            right = validate_region(home, args.right)
            matches = (
                left["transactions"] == right["transactions"]
                and left["last_hash"] == right["last_hash"]
                and left["balances_minor"] == right["balances_minor"]
            )
            print_json({"match": matches, "left": left, "right": right})
            if not matches:
                return 2
        elif args.command == "transactions":
            conn = connect(home, args.region)
            try:
                rows = conn.execute("SELECT * FROM transactions ORDER BY seq DESC LIMIT ?", (args.limit,)).fetchall()
                print_json([dict(row) for row in rows][::-1])
            finally:
                conn.close()
        elif args.command == "backup":
            backup_region(home, args.region, args.output.resolve())
            print(f"Snapshot created: {args.output.resolve()}")
        elif args.command == "history":
            print_json(load_control(home)["history"])
        elif args.command == "demo":
            run_demo(home, args.reset)
        return 0
    except (DRLabError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
