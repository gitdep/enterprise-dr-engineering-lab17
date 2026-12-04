#!/usr/bin/env python3
"""Local Phase 7 DR controller for the Enterprise DR Engineering Lab.

This tool controls HTTP traffic only. It is not a database writer-election,
quorum, or fencing mechanism and must never be pointed at production systems.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICY = ROOT / "config" / "phase7-policy.json"
REGIONS = ("A", "B")


class ControllerError(RuntimeError):
    """Expected operational error with a safe, actionable message."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def other_region(region: str) -> str:
    if region not in REGIONS:
        raise ControllerError(f"Unsupported region '{region}'. Use A or B.")
    return "B" if region == "A" else "A"


def render_nginx_config(target: str, policy: dict[str, Any]) -> str:
    if target not in REGIONS:
        raise ControllerError(f"Unsupported target '{target}'. Use A or B.")
    dns = policy["regions"][target]["service_dns"]
    return f'''server {{
    listen {int(policy["router"]["listen_port"])};
    server_name _;

    location = /healthz {{
        access_log off;
        default_type text/plain;
        return 200 "ok\\n";
    }}

    # This endpoint is served by NGINX itself, even when the selected backend is down.
    location = /router-status {{
        access_log off;
        default_type text/plain;
        return 200 "REGION_{target}\\n";
    }}

    location / {{
        proxy_pass http://{dns}:80;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 2s;
        proxy_read_timeout 5s;
    }}
}}
'''


def auto_failover_gate(
    failed_samples: int,
    candidate_successes: int,
    failure_threshold: int,
    candidate_threshold: int,
) -> bool:
    """Return true only when both the active-failure and standby-ready thresholds pass."""
    return (
        failed_samples >= failure_threshold
        and candidate_successes >= candidate_threshold
        and failure_threshold >= 1
        and candidate_threshold >= 1
    )


def parse_router_target(config_text: str, policy: dict[str, Any]) -> str:
    matches = []
    for region in REGIONS:
        dns = re.escape(policy["regions"][region]["service_dns"])
        if re.search(rf"proxy_pass\s+http://{dns}:80\s*;", config_text):
            matches.append(region)
    if len(matches) != 1:
        raise ControllerError(
            "Router ConfigMap must contain exactly one known Region A/B proxy_pass upstream."
        )
    return matches[0]


@dataclass
class RegionHealth:
    region: str
    healthy: bool
    available_replicas: int
    ready_endpoints: int
    argocd_sync: str
    argocd_health: str
    http_status: int | None
    marker_ok: bool
    reasons: list[str]


class Kubectl:
    def __init__(self, kubeconfig: Path, timeout: int = 20):
        self.kubeconfig = kubeconfig
        self.timeout = timeout

    def run(self, *args: str, input_text: str | None = None, check: bool = True) -> str:
        command = ["kubectl", "--kubeconfig", str(self.kubeconfig), *args]
        try:
            proc = subprocess.run(
                command,
                input=input_text,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ControllerError("kubectl was not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControllerError(f"kubectl timed out after {self.timeout}s: {' '.join(args)}") from exc
        if check and proc.returncode != 0:
            message = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
            raise ControllerError(f"kubectl {' '.join(args)} failed: {message}")
        return proc.stdout

    def json(self, *args: str) -> dict[str, Any]:
        raw = self.run(*args, "-o", "json")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ControllerError(f"kubectl returned invalid JSON for: {' '.join(args)}") from exc
        if not isinstance(value, dict):
            raise ControllerError("Expected a Kubernetes JSON object.")
        return value


class RegionInspector:
    def __init__(self, policy: dict[str, Any], kubectl: Kubectl):
        self.policy = policy
        self.kubectl = kubectl

    def inspect(self, region: str) -> RegionHealth:
        if region not in REGIONS:
            raise ControllerError(f"Unsupported region '{region}'.")
        cfg = self.policy["regions"][region]
        reasons: list[str] = []
        available = 0
        endpoints = 0
        sync_status = "Unknown"
        health_status = "Unknown"
        http_status: int | None = None
        marker_ok = False

        try:
            deployment = self.kubectl.json(
                "-n", cfg["namespace"], "get", "deployment", cfg["deployment"]
            )
            available = int(deployment.get("status", {}).get("availableReplicas", 0) or 0)
        except (ControllerError, TypeError, ValueError) as exc:
            reasons.append(f"Deployment unavailable: {exc}")

        try:
            slices = self.kubectl.json(
                "-n", cfg["namespace"], "get", "endpointslices.discovery.k8s.io",
                "-l", f"kubernetes.io/service-name={cfg['service']}"
            )
            # Kubernetes may serialize optional/list fields as null when a
            # Service has no backing Pods. Normalize null collections to empty
            # lists; a missing endpoint is an unhealthy Region, not a controller crash.
            for item in (slices.get("items") or []):
                for endpoint in (item.get("endpoints") or []):
                    # A nil ready condition is treated as unknown/usable, per EndpointSlice semantics.
                    conditions = endpoint.get("conditions") or {}
                    addresses = endpoint.get("addresses") or []
                    if conditions.get("ready") is not False:
                        endpoints += len(addresses)
        except ControllerError as exc:
            reasons.append(f"EndpointSlice unavailable: {exc}")

        try:
            app = self.kubectl.json(
                "-n", "argocd", "get", "application", cfg["argocd_application"]
            )
            sync_status = str(app.get("status", {}).get("sync", {}).get("status", "Unknown"))
            health_status = str(app.get("status", {}).get("health", {}).get("status", "Unknown"))
        except ControllerError as exc:
            reasons.append(f"Argo CD Application unavailable: {exc}")

        try:
            request = urllib.request.Request(cfg["http_url"], headers={"User-Agent": "dr-phase7-controller/0.7"})
            with urllib.request.urlopen(
                request, timeout=float(self.policy["health"]["http_timeout_seconds"])
            ) as response:
                http_status = int(response.status)
                body = response.read(65536).decode("utf-8", errors="replace")
                marker_ok = cfg["expected_marker"] in body
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            http_status = None
            marker_ok = False

        min_replicas = int(self.policy["health"]["min_available_replicas"])
        if available < min_replicas:
            reasons.append(f"available replicas {available} < required {min_replicas}")
        if endpoints < 1:
            reasons.append("no ready EndpointSlice addresses")
        if sync_status != "Synced":
            reasons.append(f"Argo CD sync is {sync_status}, expected Synced")
        if health_status != "Healthy":
            reasons.append(f"Argo CD health is {health_status}, expected Healthy")
        if http_status != 200:
            reasons.append(f"HTTP probe status is {http_status}, expected 200")
        if not marker_ok:
            reasons.append(f"HTTP response does not contain {cfg['expected_marker']}")

        return RegionHealth(
            region=region,
            healthy=not reasons,
            available_replicas=available,
            ready_endpoints=endpoints,
            argocd_sync=sync_status,
            argocd_health=health_status,
            http_status=http_status,
            marker_ok=marker_ok,
            reasons=reasons,
        )


class StateStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.state_path = directory / "state.json"
        self.events_path = directory / "events.jsonl"
        self.lock_path = directory / "controller.lock"
        directory.mkdir(parents=True, exist_ok=True)

    def locked(self):
        class Lock:
            def __init__(self, path: Path):
                self.path = path
                self.handle = None
            def __enter__(self):
                self.handle = self.path.open("a+")
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            def __exit__(self, exc_type, exc, tb):
                assert self.handle is not None
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
                self.handle.close()
        return Lock(self.lock_path)

    def read(self) -> dict[str, Any] | None:
        if not self.state_path.exists():
            return None
        try:
            value = json.loads(self.state_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise ControllerError(f"Cannot read Phase 7 state file {self.state_path}: {exc}") from exc
        return value if isinstance(value, dict) else None

    def write(self, state: dict[str, Any]) -> None:
        temp = self.state_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
        os.replace(temp, self.state_path)

    def event(self, event_type: str, **fields: Any) -> None:
        record = {"event_id": str(uuid.uuid4()), "timestamp": utc_now(), "event": event_type, **fields}
        with self.events_path.open("a") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


class RouterManager:
    def __init__(self, policy: dict[str, Any], kubectl: Kubectl):
        self.policy = policy
        self.kubectl = kubectl
        self.router = policy["router"]

    def _base_args(self) -> tuple[str, ...]:
        return ("-n", self.router["namespace"])

    def get_config(self) -> str:
        obj = self.kubectl.json(*self._base_args(), "get", "configmap", self.router["configmap"])
        config = obj.get("data", {}).get(self.router["config_key"])
        if not isinstance(config, str):
            raise ControllerError("Router ConfigMap is missing its expected NGINX configuration key.")
        return config

    def pod_uids(self) -> set[str]:
        pods = self.kubectl.json(*self._base_args(), "get", "pods", "-l", "app=dr-router")
        return {
            str(item.get("metadata", {}).get("uid"))
            for item in pods.get("items", [])
            if item.get("metadata", {}).get("uid")
        }

    def _exec(self, *command: str, check: bool = True) -> str:
        return self.kubectl.run(
            *self._base_args(), "exec", f"deployment/{self.router['deployment']}",
            "-c", self.router["container"], "--", *command, check=check
        )

    def _router_status(self) -> str:
        body = self._exec(
            "sh", "-c",
            f"wget -qO- http://127.0.0.1:{int(self.router['listen_port'])}/router-status"
        )
        expected = {self.policy["regions"][region]["expected_marker"]: region for region in REGIONS}
        matches = [region for marker, region in expected.items() if marker in body]
        if len(matches) != 1:
            raise ControllerError(f"Router status endpoint returned an unknown or ambiguous marker: {body[:200]!r}")
        return matches[0]

    def current_target(self) -> str:
        configured = parse_router_target(self.get_config(), self.policy)
        observed = self._router_status()
        if configured != observed:
            raise ControllerError(
                f"Router state mismatch: ConfigMap targets Region {configured}, "
                f"but the running NGINX process reports Region {observed}. Refusing further automation."
            )
        return observed

    def _patch_config(self, config: str) -> None:
        patch = json.dumps({"data": {self.router["config_key"]: config}})
        self.kubectl.run(
            *self._base_args(), "patch", "configmap", self.router["configmap"],
            "--type", "merge", "-p", patch
        )

    def _projection_diagnostic(self, target: str) -> str:
        """Report ConfigMap and mounted-file targets after a projection timeout."""
        details: list[str] = []
        try:
            configmap_target = parse_router_target(self.get_config(), self.policy)
            details.append(f"ConfigMap target={configmap_target}")
        except ControllerError as exc:
            details.append(f"ConfigMap target=unknown ({exc})")
        try:
            mounted = self._exec("sh", "-c", "cat /etc/nginx/conf.d/default.conf")
            mounted_target = parse_router_target(mounted, self.policy)
            details.append(f"mounted file target={mounted_target}")
        except ControllerError as exc:
            details.append(f"mounted file target=unknown ({exc})")
        details.append(f"expected target={target}")
        return "; ".join(details)

    def _wait_for_projection(self, target: str) -> None:
        expected_line = f"proxy_pass http://{self.policy['regions'][target]['service_dns']}:80;"
        # ConfigMap volume updates are asynchronous. Allow kubelet's projection
        # and cache propagation to complete instead of assuming a 35s bound.
        timeout_seconds = 120
        deadline = time.monotonic() + timeout_seconds
        last_error = "projection not yet visible"
        while time.monotonic() < deadline:
            try:
                # Read the complete projected file. This is more useful than
                # grep's exit status when diagnosing stale or malformed content.
                rendered = self._exec("sh", "-c", "cat /etc/nginx/conf.d/default.conf")
                if expected_line in rendered:
                    return
                try:
                    mounted_target = parse_router_target(rendered, self.policy)
                    last_error = f"mounted file still targets Region {mounted_target}"
                except ControllerError as exc:
                    last_error = f"mounted file is not a recognized router config: {exc}"
            except ControllerError as exc:
                last_error = str(exc)
            time.sleep(1)
        diagnostic = self._projection_diagnostic(target)
        raise ControllerError(
            f"ConfigMap projection did not reach Router within {timeout_seconds}s: "
            f"{last_error}; {diagnostic}"
        )

    def _reload_and_check_status(self, target: str) -> None:
        self._wait_for_projection(target)
        self._exec("sh", "-c", "nginx -t && nginx -s reload")
        deadline = time.monotonic() + 10
        last_observed = "unknown"
        while time.monotonic() < deadline:
            try:
                last_observed = self._router_status()
                if last_observed == target:
                    return
            except ControllerError as exc:
                last_observed = str(exc)
            time.sleep(0.25)
        raise ControllerError(
            f"NGINX reload did not converge within 10s: /router-status reported {last_observed}, expected {target}."
        )

    def switch(self, target: str) -> dict[str, Any]:
        if target not in REGIONS:
            raise ControllerError("Target must be A or B.")
        before = self.current_target()
        previous_config = self.get_config()
        if before == target:
            return {"changed": False, "from": before, "to": target, "router_pod_restarted": False}

        pod_uids_before = self.pod_uids()
        if not pod_uids_before:
            raise ControllerError("No Router Pod is available; refusing traffic cutover.")

        try:
            self._patch_config(render_nginx_config(target, self.policy))
            self._reload_and_check_status(target)

            marker = self.policy["regions"][target]["expected_marker"]
            body = self._exec(
                "sh", "-c", f"wget -qO- http://127.0.0.1:{int(self.router['listen_port'])}/"
            )
            if marker not in body:
                raise ControllerError(
                    f"Router points to {target}, but proxied response did not contain {marker}; got {body[:200]!r}"
                )

            pod_uids_after = self.pod_uids()
            if not pod_uids_after or pod_uids_before != pod_uids_after:
                raise ControllerError("Router Pod UID changed during cutover; expected graceful in-place reload.")
        except ControllerError as switch_error:
            try:
                self._patch_config(previous_config)
                self._reload_and_check_status(before)
                restored_uids = self.pod_uids()
                if not restored_uids or restored_uids != pod_uids_before:
                    raise ControllerError("Router Pod UID changed while restoring the previous route.")
            except ControllerError as rollback_error:
                raise ControllerError(
                    f"Cutover to Region {target} failed ({switch_error}); automatic route rollback also failed "
                    f"({rollback_error}). Router state requires operator inspection."
                ) from rollback_error
            raise ControllerError(
                f"Cutover to Region {target} failed; previous Region {before} route was restored: {switch_error}"
            ) from switch_error

        return {
            "changed": True, "from": before, "to": target,
            "router_pod_restarted": False, "response_marker": marker,
        }


class DRController:
    def __init__(self, policy_path: Path):
        try:
            self.policy = json.loads(policy_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise ControllerError(f"Cannot load policy {policy_path}: {exc}") from exc
        self._validate_policy()
        kubeconfig_value = os.environ.get("KUBECONFIG") or self.policy.get("kubeconfig")
        if not kubeconfig_value:
            raise ControllerError("KUBECONFIG is not configured in environment or policy file.")
        kubeconfig = Path(kubeconfig_value)
        if not kubeconfig.is_absolute():
            kubeconfig = ROOT / kubeconfig
        self.kubectl = Kubectl(kubeconfig)
        state_dir = Path(self.policy.get("state_directory", ".dr-phase7"))
        if not state_dir.is_absolute():
            state_dir = ROOT / state_dir
        self.store = StateStore(state_dir)
        self.inspector = RegionInspector(self.policy, self.kubectl)
        self.router = RouterManager(self.policy, self.kubectl)

    def _validate_policy(self) -> None:
        try:
            if set(self.policy["regions"].keys()) != set(REGIONS):
                raise ValueError("regions must define exactly A and B")
            if self.policy["default_region"] not in REGIONS:
                raise ValueError("default_region must be A or B")
            for region in REGIONS:
                for key in ("namespace", "deployment", "service", "argocd_application", "http_url", "expected_marker", "service_dns"):
                    if not self.policy["regions"][region].get(key):
                        raise ValueError(f"region {region} is missing {key}")
            if int(self.policy["health"]["failure_threshold"]) < 1:
                raise ValueError("failure_threshold must be >= 1")
            if int(self.policy["health"]["candidate_success_threshold"]) < 1:
                raise ValueError("candidate_success_threshold must be >= 1")
        except (KeyError, TypeError, ValueError) as exc:
            raise ControllerError(f"Invalid Phase 7 policy: {exc}") from exc

    def snapshot(self) -> dict[str, Any]:
        a = self.inspector.inspect("A")
        b = self.inspector.inspect("B")
        active = self.router.current_target()
        saved = self.store.read()
        if saved is None:
            saved = {"active_region": active, "generation": 0, "created_at": utc_now(), "last_transition": None}
            self.store.write(saved)
        elif saved.get("active_region") != active:
            self.store.event(
                "router_state_reconciled", previous_state_region=saved.get("active_region"),
                observed_router_region=active
            )
            saved["active_region"] = active
            saved["reconciled_at"] = utc_now()
            self.store.write(saved)
        return {"active_region": active, "state": saved, "regions": {"A": a, "B": b}}

    def cutover(self, target: str, approved: bool, reason: str = "operator-approved cutover") -> dict[str, Any]:
        if target not in REGIONS:
            raise ControllerError("Target must be A or B.")
        if not approved:
            raise ControllerError("Cutover is gated. Re-run with --approve after reviewing the plan.")
        with self.store.locked():
            current = self.router.current_target()
            if current == target:
                self.store.event("cutover_noop", active_region=current, target_region=target, reason=reason)
                return {"changed": False, "from": current, "to": target}
            health = self.inspector.inspect(target)
            if not health.healthy:
                self.store.event(
                    "cutover_blocked_target_unhealthy", active_region=current, target_region=target,
                    reasons=health.reasons, reason=reason
                )
                raise ControllerError(
                    f"Cutover blocked: target Region {target} is not healthy: " + "; ".join(health.reasons)
                )
            result = self.router.switch(target)
            old = self.store.read() or {}
            state = {
                "active_region": target,
                "generation": int(old.get("generation", 0)) + (1 if result.get("changed") else 0),
                "created_at": old.get("created_at", utc_now()),
                "last_transition": utc_now() if result.get("changed") else old.get("last_transition"),
                "last_reason": reason,
            }
            self.store.write(state)
            self.store.event(
                "traffic_cutover_succeeded" if result.get("changed") else "cutover_noop",
                previous_region=current, active_region=target, generation=state["generation"],
                router_pod_restarted=result.get("router_pod_restarted", False),
                response_marker=result.get("response_marker"), reason=reason
            )
            return result

    def failback(self, target: str, approved: bool) -> dict[str, Any]:
        if target not in REGIONS:
            raise ControllerError("Failback target must be A or B.")
        if target != self.policy["default_region"]:
            raise ControllerError(
                f"Failback target must be the configured default Region {self.policy['default_region']}. "
                "Use the cutover command for a different traffic move."
            )
        current = self.router.current_target()
        if current == target:
            self.store.event("failback_noop", active_region=current, target_region=target)
            return {"changed": False, "from": current, "to": target}
        if not approved:
            raise ControllerError("Failback is gated. Re-run with --approve after reviewing the plan.")
        checks = int(self.policy["health"]["recovery_observations"])
        interval = float(self.policy["health"]["recovery_interval_seconds"])
        observations: list[RegionHealth] = []
        for index in range(checks):
            report = self.inspector.inspect(target)
            observations.append(report)
            print(
                f"[p7] recovery check {index + 1}/{checks} for Region {target}: "
                f"{'HEALTHY' if report.healthy else 'UNHEALTHY'}",
                flush=True,
            )
            if not report.healthy:
                self.store.event("failback_blocked_target_unhealthy", active_region=current, target_region=target, reasons=report.reasons)
                raise ControllerError("Failback blocked: target did not remain healthy: " + "; ".join(report.reasons))
            if index < checks - 1:
                time.sleep(interval)
        return self.cutover(target, approved=True, reason=f"controlled failback after {checks} healthy observations")

    def watch(self, auto_failover: bool, cycles: int, interval_override: int | None = None) -> None:
        automation = self.policy["automation"]
        if auto_failover and not automation.get("auto_failover_enabled", False):
            raise ControllerError(
                "Automatic failover is disabled by policy. Set automation.auto_failover_enabled=true "
                "in config/phase7-policy.json, review the risk, then run watch again."
            )
        interval = float(interval_override or automation["poll_interval_seconds"])
        failure_threshold = int(self.policy["health"]["failure_threshold"])
        candidate_threshold = int(self.policy["health"]["candidate_success_threshold"])
        failed_samples = 0
        candidate_successes = 0
        previous_active: str | None = None
        count = 0
        print(
            f"[p7] watch started: mode={'AUTO-FAILOVER' if auto_failover else 'OBSERVE-ONLY'}, "
            f"interval={interval}s, failure_threshold={failure_threshold}, candidate_threshold={candidate_threshold}"
        )
        try:
            while cycles == 0 or count < cycles:
                active = self.router.current_target()
                candidate = other_region(active)
                active_report = self.inspector.inspect(active)
                candidate_report = self.inspector.inspect(candidate)
                if previous_active != active:
                    failed_samples = 0
                    candidate_successes = 0
                    previous_active = active
                failed_samples = failed_samples + 1 if not active_report.healthy else 0
                candidate_successes = candidate_successes + 1 if candidate_report.healthy else 0
                print(
                    f"[p7] active={active}:{'HEALTHY' if active_report.healthy else 'UNHEALTHY'} "
                    f"({failed_samples}/{failure_threshold} failures); "
                    f"candidate={candidate}:{'HEALTHY' if candidate_report.healthy else 'UNHEALTHY'} "
                    f"({candidate_successes}/{candidate_threshold} successes)"
                )
                self.store.event(
                    "health_observation", active_region=active, candidate_region=candidate,
                    active_healthy=active_report.healthy, candidate_healthy=candidate_report.healthy,
                    consecutive_active_failures=failed_samples,
                    consecutive_candidate_successes=candidate_successes,
                )
                if (
                    auto_failover
                    and auto_failover_gate(
                        failed_samples, candidate_successes, failure_threshold, candidate_threshold
                    )
                ):
                    try:
                        self.cutover(candidate, approved=True, reason="policy-driven automatic failover")
                        failed_samples = 0
                        candidate_successes = 0
                        previous_active = candidate
                    except ControllerError as exc:
                        print(f"[p7] automatic cutover was blocked; monitoring continues: {exc}")
                        self.store.event(
                            "automatic_cutover_blocked", active_region=active,
                            candidate_region=candidate, error=str(exc)
                        )
                count += 1
                if cycles == 0 or count < cycles:
                    time.sleep(interval)
        except KeyboardInterrupt:
            print("\n[p7] watch stopped by operator.")


def format_health(report: RegionHealth) -> str:
    state = "HEALTHY" if report.healthy else "UNHEALTHY"
    return (
        f"Region {report.region}: {state}\n"
        f"  available replicas : {report.available_replicas}\n"
        f"  ready endpoints    : {report.ready_endpoints}\n"
        f"  Argo CD            : {report.argocd_sync}/{report.argocd_health}\n"
        f"  HTTP               : {report.http_status}, marker_ok={report.marker_ok}\n"
        + ("  reasons            : " + "; ".join(report.reasons) + "\n" if report.reasons else "")
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Phase 7 automated regional failover controller (local lab only).")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY, help="Path to Phase 7 policy JSON")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Show region health and current Router target")
    sub.add_parser("plan", help="Evaluate current active/candidate readiness without changing traffic")
    cut = sub.add_parser("cutover", help="Request an operator-approved traffic cutover")
    cut.add_argument("--target", choices=REGIONS, required=True)
    cut.add_argument("--approve", action="store_true", help="Explicitly approve the traffic cutover")
    back = sub.add_parser("failback", help="Return traffic after repeated recovery checks")
    back.add_argument("--target", choices=REGIONS, required=True)
    back.add_argument("--approve", action="store_true", help="Explicitly approve controlled failback")
    watch = sub.add_parser("watch", help="Continuously observe regions; auto-failover is opt-in and policy-gated")
    watch.add_argument("--auto-failover", action="store_true", help="Allow policy-enabled automatic failover")
    watch.add_argument("--cycles", type=int, default=0, help="Number of observations; 0 runs until Ctrl+C")
    watch.add_argument("--interval", type=int, default=None, help="Override policy poll interval in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        controller = DRController(args.policy)
        if args.command == "status":
            snapshot = controller.snapshot()
            print(f"Router active region: {snapshot['active_region']}")
            for region in REGIONS:
                print(format_health(snapshot["regions"][region]))
            print(f"State file: {controller.store.state_path}")
            print(f"Audit log : {controller.store.events_path}")
            return 0 if all(x.healthy for x in snapshot["regions"].values()) else 2
        if args.command == "plan":
            snapshot = controller.snapshot()
            active = snapshot["active_region"]
            candidate = other_region(active)
            active_health = snapshot["regions"][active]
            candidate_health = snapshot["regions"][candidate]
            print(f"Active region: {active} ({'HEALTHY' if active_health.healthy else 'UNHEALTHY'})")
            print(f"Candidate    : {candidate} ({'HEALTHY' if candidate_health.healthy else 'UNHEALTHY'})")
            if candidate_health.healthy:
                print("Candidate readiness gate: PASS")
            else:
                print("Candidate readiness gate: BLOCKED — " + "; ".join(candidate_health.reasons))
            if active_health.healthy:
                print("Failover decision: NO-GO — active region is healthy; no reason to move traffic.")
            elif candidate_health.healthy:
                print("Failover decision: CANDIDATE — active is unhealthy and standby is ready; approval/policy threshold still required.")
            else:
                print("Failover decision: NO-GO — neither active nor candidate is healthy.")
            return 0 if candidate_health.healthy else 2
        if args.command == "cutover":
            result = controller.cutover(args.target, approved=args.approve)
            print(json.dumps(result, indent=2))
            print("PASS: Router traffic now serves " + args.target if result.get("changed") else "NO-OP: Router already serves " + args.target)
            return 0
        if args.command == "failback":
            result = controller.failback(args.target, approved=args.approve)
            print(json.dumps(result, indent=2))
            print("PASS: controlled failback now serves " + args.target if result.get("changed") else "NO-OP: Router already serves " + args.target)
            return 0
        if args.command == "watch":
            if args.cycles < 0:
                raise ControllerError("--cycles must be >= 0.")
            controller.watch(args.auto_failover, args.cycles, args.interval)
            return 0
        raise ControllerError("Unknown command.")
    except ControllerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except BlockingIOError:
        print("ERROR: another Phase 7 controller operation holds the local lock.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
