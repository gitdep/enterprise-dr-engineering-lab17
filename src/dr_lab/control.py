from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .store import DRLabError, initialize_region

DEFAULT_REGIONS = ("A", "B")


def control_path(home: Path) -> Path:
    return home / "control.json"


def load_control(home: Path) -> dict[str, Any]:
    path = control_path(home)
    if not path.exists():
        raise DRLabError(f"Lab not initialized. Run: python -m dr_lab --home {home} init")
    return json.loads(path.read_text(encoding="utf-8"))


def save_control(home: Path, control: dict[str, Any]) -> None:
    path = control_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(control, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def initialize_lab(home: Path, reset: bool = False) -> None:
    if control_path(home).exists() and not reset:
        raise DRLabError(f"Lab already exists at {home}; use a new --home or --reset")
    if reset and home.exists():
        import shutil
        shutil.rmtree(home)
    home.mkdir(parents=True, exist_ok=True)
    for region in DEFAULT_REGIONS:
        initialize_region(home, region)
    control = {
        "lab_version": "0.1.0",
        "active_region": "A",
        "epoch": 1,
        "writes_enabled": True,
        "phase": "NORMAL",
        "regions": {
            "A": {"available": True, "role": "PRIMARY"},
            "B": {"available": True, "role": "STANDBY"},
        },
        "pending_failback_target": None,
        "history": [{"event": "LAB_INITIALIZED", "epoch": 1}],
        "warning": "Local simulator control plane; not a production fencing/quorum implementation.",
    }
    save_control(home, control)
