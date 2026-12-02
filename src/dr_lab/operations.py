from __future__ import annotations

from pathlib import Path
from typing import Any

from .control import load_control, save_control
from .store import (
    DRLabError, metadata, connect, replicate, reseed_region_from_source,
    validate_region, region_summary,
)


def set_region_availability(home: Path, region: str, available: bool) -> dict[str, Any]:
    control = load_control(home)
    if region not in control["regions"]:
        raise DRLabError(f"Unknown region {region}")
    control["regions"][region]["available"] = available
    if not available and region == control["active_region"]:
        control["writes_enabled"] = False
        control["phase"] = "INCIDENT"
    elif available:
        # Bringing an old primary back does not grant it write authority.
        if region != control["active_region"]:
            control["regions"][region]["role"] = "STANDBY"
    control["history"].append({"event": "REGION_UP" if available else "REGION_DOWN", "region": region, "epoch": control["epoch"]})
    save_control(home, control)
    return control


def _seq(home: Path, region: str) -> int:
    conn = connect(home, region)
    try:
        return metadata(conn)[0]
    finally:
        conn.close()


def failover(
    home: Path,
    target: str,
    max_rpo_transactions: int = 0,
    accept_data_loss: bool = False,
    confirmation: str | None = None,
) -> dict[str, Any]:
    control = load_control(home)
    source = control["active_region"]
    if target == source or target not in control["regions"]:
        raise DRLabError(f"Invalid failover target: {target}")
    if control["regions"][target]["available"] is not True:
        raise DRLabError(f"Target region {target} is unavailable")
    if control["regions"][source]["available"]:
        raise DRLabError(
            f"Source region {source} is still marked available; declare/fence the outage first"
        )
    source_seq = _seq(home, source)
    target_seq = _seq(home, target)
    lag = source_seq - target_seq
    if lag < 0:
        raise DRLabError("DR target is ahead of source; investigate divergence")
    if lag > max_rpo_transactions:
        if not accept_data_loss or confirmation != "ACCEPT-DATA-LOSS":
            raise DRLabError(
                f"RPO gate failed: {lag} transactions are not present in {target}. "
                f"Policy permits {max_rpo_transactions}. For this disposable lab only, "
                "re-run with --accept-data-loss --confirm-data-loss ACCEPT-DATA-LOSS "
                "after explicitly accepting the simulated loss."
            )
    # Simulated fence: central control file is the single authority in this local lab.
    # Production must use independent quorum/lease/fencing enforced at the data plane.
    control["writes_enabled"] = False
    control["phase"] = "PROMOTING"
    control["epoch"] += 1
    control["regions"][source]["role"] = "FENCED"
    control["regions"][target]["role"] = "PRIMARY"
    control["active_region"] = target
    control["regions"][source]["available"] = False
    control["writes_enabled"] = True
    control["phase"] = "DR_ACTIVE"
    result = {
        "event": "FAILOVER_COMPLETED",
        "source": source,
        "target": target,
        "old_source_transactions": source_seq,
        "target_transactions": target_seq,
        "simulated_transaction_gap": lag,
        "new_epoch": control["epoch"],
    }
    control["history"].append(result)
    save_control(home, control)
    return result


def failback_prepare(home: Path, target: str) -> dict[str, Any]:
    control = load_control(home)
    source = control["active_region"]
    if control["phase"] != "DR_ACTIVE":
        raise DRLabError(f"Failback prepare requires DR_ACTIVE, current phase={control['phase']}")
    if target == source or target not in control["regions"]:
        raise DRLabError(f"Invalid failback target: {target}")
    if not control["regions"][target]["available"]:
        raise DRLabError(f"Failback target {target} is not recovered/available")

    # Freeze writes before final synchronization. Real systems may use online catch-up
    # followed by a short quiesce/consistency-barrier window.
    control["writes_enabled"] = False
    control["phase"] = "FAILBACK_FREEZE"
    control["pending_failback_target"] = target
    control["history"].append({"event": "FAILBACK_WRITE_FREEZE", "source": source, "target": target, "epoch": control["epoch"]})
    save_control(home, control)

    copied = 0
    reseeded = False
    try:
        source_validation = validate_region(home, source)
        target_validation = validate_region(home, target)
        # If the old primary contains an unreplicated/divergent tail, do not try
        # to merge it. Rebuild the non-writer target from the current authority.
        if (
            target_validation["transactions"] > source_validation["transactions"]
            or (
                target_validation["transactions"] == source_validation["transactions"]
                and target_validation["last_hash"] != source_validation["last_hash"]
            )
        ):
            reseed_region_from_source(home, source, target)
            reseeded = True
        else:
            try:
                copied = replicate(home, source, target)
            except DRLabError:
                # Divergent history at an existing sequence means the target
                # cannot be incrementally caught up. Re-seed from authority.
                reseed_region_from_source(home, source, target)
                reseeded = True

        source_validation = validate_region(home, source)
        target_validation = validate_region(home, target)
        if source_validation["last_hash"] != target_validation["last_hash"]:
            raise DRLabError("Failback validation failed: journal hash mismatch")
        if source_validation["balances_minor"] != target_validation["balances_minor"]:
            raise DRLabError("Failback validation failed: balances mismatch")
    except Exception:
        # Keep writes frozen: operator must inspect and explicitly abort/resume.
        raise

    result = {
        "event": "FAILBACK_PREPARED",
        "source": source,
        "target": target,
        "transactions_replicated": copied,
        "target_reseeded_from_authoritative_source": reseeded,
        "watermark": source_validation["transactions"],
        "journal_hash": source_validation["last_hash"],
        "writes_frozen": True,
    }
    control["history"].append(result)
    save_control(home, control)
    return result


def failback_cutover(home: Path) -> dict[str, Any]:
    control = load_control(home)
    if control["phase"] != "FAILBACK_FREEZE" or control["writes_enabled"]:
        raise DRLabError("Failback cutover requires a prepared, write-frozen state")
    source = control["active_region"]
    target = control["pending_failback_target"]
    if not target:
        raise DRLabError("No pending failback target")
    if not control["regions"][target]["available"]:
        raise DRLabError("Failback target became unavailable")
    source_validation = validate_region(home, source)
    target_validation = validate_region(home, target)
    if source_validation["last_hash"] != target_validation["last_hash"]:
        raise DRLabError("Cutover blocked: journal hash mismatch")
    if source_validation["balances_minor"] != target_validation["balances_minor"]:
        raise DRLabError("Cutover blocked: account balance mismatch")

    old_epoch = control["epoch"]
    control["epoch"] += 1
    control["active_region"] = target
    control["regions"][target]["role"] = "PRIMARY"
    control["regions"][source]["role"] = "STANDBY"
    control["pending_failback_target"] = None
    control["writes_enabled"] = True
    control["phase"] = "NORMAL"
    result = {
        "event": "FAILBACK_CUTOVER_COMPLETED",
        "old_primary": source,
        "new_primary": target,
        "old_epoch": old_epoch,
        "new_epoch": control["epoch"],
        "transactions_at_cutover": target_validation["transactions"],
        "journal_hash": target_validation["last_hash"],
    }
    control["history"].append(result)
    save_control(home, control)
    return result


def failback_abort(home: Path) -> dict[str, Any]:
    control = load_control(home)
    if control["phase"] != "FAILBACK_FREEZE":
        raise DRLabError("Failback abort is only available before writer cutover")
    active = control["active_region"]
    control["writes_enabled"] = True
    control["phase"] = "DR_ACTIVE"
    control["pending_failback_target"] = None
    result = {"event": "FAILBACK_ABORTED", "active_region": active, "epoch": control["epoch"]}
    control["history"].append(result)
    save_control(home, control)
    return result


def status(home: Path) -> dict[str, Any]:
    control = load_control(home)
    regions: dict[str, Any] = {}
    for name, spec in control["regions"].items():
        summary = region_summary(home, name)
        regions[name] = summary | spec
    active = control["active_region"]
    standby = next((r for r in regions if r != active), None)
    lag = None
    divergence = None
    if standby:
        delta = regions[active]["transactions"] - regions[standby]["transactions"]
        lag = max(0, delta)
        divergence = max(0, -delta)
    return {
        "phase": control["phase"],
        "active_region": active,
        "epoch": control["epoch"],
        "writes_enabled": control["writes_enabled"],
        "replication_gap_transactions": lag,
        "standby_ahead_transactions": divergence,
        "regions": regions,
        "warning": control["warning"],
    }
