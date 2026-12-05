"""Command-line interface for Phase 9 Local Lab authority exercises."""
from __future__ import annotations

import argparse
import json

from .exercise import run_authority_exercise
from .models import QuorumConfig
from .store import AuthorityStore


def main() -> None:
    parser = argparse.ArgumentParser(description="DR Production 2.0 Phase 9 local authority lab")
    sub = parser.add_subparsers(dest="command", required=True)
    exercise = sub.add_parser("exercise", help="run deterministic authority/fencing scenarios")
    exercise.add_argument("--db", default=None, help="optional persistent authority SQLite path")
    status = sub.add_parser("status", help="show the local authority store state")
    status.add_argument("--db", default=".dr-phase9/authority.db")
    args = parser.parse_args()
    if args.command == "exercise":
        result = run_authority_exercise(args.db)
    else:
        store = AuthorityStore(args.db)
        lease = store.current_lease()
        result = {"database": str(store.database), "config": store.config.to_dict(),
                  "current_lease": lease.to_dict() if lease else None,
                  "integrity": store.integrity_check(), "events": len(store.list_events())}
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "exercise" and not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
