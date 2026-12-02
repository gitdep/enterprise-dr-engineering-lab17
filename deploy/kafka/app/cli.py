"""Small command dispatcher for the Phase 5 Kafka lab image."""

from __future__ import annotations

import argparse
import importlib
import sys


COMMAND_MODULES = {
    "produce": "app.producer",
    "consume": "app.consumer",
    "verify": "app.verify",
    "lag-probe": "app.lag_probe",
}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        parser = argparse.ArgumentParser(prog="dr-kafka-lab")
        parser.add_argument("command", choices=tuple(COMMAND_MODULES))
        parser.print_help()
        raise SystemExit(0)

    command = sys.argv[1]
    if command not in COMMAND_MODULES:
        raise SystemExit(f"unknown command {command!r}; choose from: {', '.join(COMMAND_MODULES)}")

    module = importlib.import_module(COMMAND_MODULES[command])
    old_argv = sys.argv
    try:
        sys.argv = [old_argv[0], *old_argv[2:]]
        raise SystemExit(module.main())
    finally:
        sys.argv = old_argv
