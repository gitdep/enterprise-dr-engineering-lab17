from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "phase7" / "controller.py"
spec = importlib.util.spec_from_file_location("phase7_controller", MODULE_PATH)
controller = importlib.util.module_from_spec(spec)
assert spec.loader is not None
import sys
sys.modules[spec.name] = controller
spec.loader.exec_module(controller)


class FakeRouter:
    def __init__(self, active="A"):
        self.active = active
        self.switch_calls = []
    def current_target(self):
        return self.active
    def switch(self, target):
        previous = self.active
        self.active = target
        self.switch_calls.append(target)
        return {"changed": True, "from": previous, "to": target, "router_pod_restarted": False, "response_marker": f"REGION_{target}"}


class FakeInspector:
    def __init__(self, reports):
        self.reports = reports
        self.calls = []
    def inspect(self, region):
        self.calls.append(region)
        return self.reports[region]


class FakeRouterKubectl:
    def __init__(self, policy, proxy_body=None):
        self.policy = policy
        self.config = controller.render_nginx_config("A", policy)
        self.runtime_region = "A"
        self.proxy_body = proxy_body
        self.uid = "router-pod-uid-1"

    def json(self, *args):
        if "configmap" in args:
            return {"data": {"default.conf": self.config}}
        if "pods" in args:
            return {"items": [{"metadata": {"uid": self.uid}}]}
        raise AssertionError(f"Unexpected kubectl JSON request: {args}")

    def run(self, *args, **kwargs):
        if "patch" in args and "configmap" in args:
            patch_text = args[args.index("-p") + 1]
            self.config = json.loads(patch_text)["data"]["default.conf"]
            return "patched\n"
        joined = " ".join(str(value) for value in args)
        if "nginx -t && nginx -s reload" in joined:
            self.runtime_region = controller.parse_router_target(self.config, self.policy)
            return "reload successful\n"
        if "/router-status" in joined:
            return f"REGION_{self.runtime_region}\n"
        if "wget -qO-" in joined:
            return self.proxy_body if self.proxy_body is not None else f"REGION_{self.runtime_region}\n"
        if "grep -F" in joined or "cat /etc/nginx/conf.d/default.conf" in joined:
            return self.config
        raise AssertionError(f"Unexpected kubectl command: {args}")


class Phase7ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads((ROOT / "config" / "phase7-policy.json").read_text())

    def test_inspector_treats_null_endpoint_slices_as_zero_ready_endpoints(self):
        class NullEndpointKubectl:
            def __init__(self, slices):
                self.slices = slices
            def json(self, *args):
                joined = " ".join(str(value) for value in args)
                if "deployment" in joined:
                    return {"status": {"availableReplicas": 0}}
                if "endpointslices" in joined:
                    return self.slices
                if "application" in joined:
                    return {"status": {"sync": {"status": "Synced"}, "health": {"status": "Healthy"}}}
                raise AssertionError(f"Unexpected Kubernetes request: {args}")

        cases = [
            ("null items", {"items": None}),
            ("null endpoints", {"items": [{"endpoints": None}]}),
            ("null addresses", {"items": [{"endpoints": [{"conditions": {"ready": True}, "addresses": None}]}]}),
        ]
        for label, slices in cases:
            with self.subTest(label=label):
                inspector = controller.RegionInspector(self.policy, NullEndpointKubectl(slices))
                with patch.object(controller.urllib.request, "urlopen", side_effect=controller.urllib.error.URLError("no backend")):
                    report = inspector.inspect("A")
                self.assertFalse(report.healthy)
                self.assertEqual(report.ready_endpoints, 0)
                self.assertIn("no ready EndpointSlice addresses", report.reasons)

    def test_render_nginx_config_routes_to_requested_region(self):
        for region, dns in (("A", "region-web.region-a.svc.cluster.local"),
                            ("B", "region-web.region-b.svc.cluster.local")):
            with self.subTest(region=region):
                config = controller.render_nginx_config(region, self.policy)
                self.assertIn(f"proxy_pass http://{dns}:80;", config)
                self.assertIn("location = /healthz", config)
                self.assertIn(f'return 200 "REGION_{region}\\n"', config)
                self.assertIn("location = /router-status", config)
                self.assertIn("proxy_connect_timeout 2s", config)

    def test_render_rejects_unknown_region(self):
        with self.assertRaises(controller.ControllerError):
            controller.render_nginx_config("C", self.policy)

    def test_parse_router_target_recognizes_both_regions(self):
        for region in ("A", "B"):
            config = controller.render_nginx_config(region, self.policy)
            self.assertEqual(controller.parse_router_target(config, self.policy), region)

    def test_parse_router_target_fails_closed_for_unknown_upstream(self):
        with self.assertRaises(controller.ControllerError):
            controller.parse_router_target("proxy_pass http://untrusted.example:80;", self.policy)

    def test_parse_router_target_fails_closed_for_multiple_upstreams(self):
        config = (
            "proxy_pass http://region-web.region-a.svc.cluster.local:80;\n"
            "proxy_pass http://region-web.region-b.svc.cluster.local:80;"
        )
        with self.assertRaisesRegex(controller.ControllerError, "exactly one"):
            controller.parse_router_target(config, self.policy)

    def test_router_current_target_compares_configmap_with_live_nginx_status(self):
        class StubKubectl:
            def __init__(self, status_marker):
                self.status_marker = status_marker
            def json(self, *args):
                return {"data": {"default.conf": controller.render_nginx_config("A", Phase7ControllerTests.policy)}}
            def run(self, *args, **kwargs):
                return self.status_marker

        router = controller.RouterManager(self.policy, StubKubectl("REGION_A\n"))
        self.assertEqual(router.current_target(), "A")

        router = controller.RouterManager(self.policy, StubKubectl("REGION_B\n"))
        with self.assertRaisesRegex(controller.ControllerError, "Router state mismatch"):
            router.current_target()

    def test_wait_for_projection_retries_until_mounted_config_matches(self):
        router = controller.RouterManager(self.policy, object())
        stale = controller.render_nginx_config("B", self.policy)
        projected = controller.render_nginx_config("A", self.policy)
        outputs = [stale, stale, projected]
        calls = []

        def fake_exec(*command, check=True):
            calls.append(command)
            return outputs.pop(0)

        router._exec = fake_exec
        with patch.object(controller.time, "sleep") as sleep:
            router._wait_for_projection("A")
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleep.call_count, 2)

    def test_router_switch_verifies_successful_in_place_reload(self):
        fake = FakeRouterKubectl(self.policy)
        router = controller.RouterManager(self.policy, fake)
        result = router.switch("B")
        self.assertEqual(result["to"], "B")
        self.assertFalse(result["router_pod_restarted"])
        self.assertEqual(router.current_target(), "B")

    def test_router_switch_rolls_back_when_proxy_response_is_wrong(self):
        fake = FakeRouterKubectl(self.policy, proxy_body="unexpected backend response")
        router = controller.RouterManager(self.policy, fake)
        with self.assertRaisesRegex(controller.ControllerError, "previous Region A route was restored"):
            router.switch("B")
        self.assertEqual(router.current_target(), "A")
        self.assertIn("region-a.svc.cluster.local", fake.config)

    def test_automatic_failover_requires_both_thresholds(self):
        self.assertFalse(controller.auto_failover_gate(2, 2, 3, 2))
        self.assertFalse(controller.auto_failover_gate(3, 1, 3, 2))
        self.assertTrue(controller.auto_failover_gate(3, 2, 3, 2))
        self.assertFalse(controller.auto_failover_gate(0, 0, 0, 0))

    def test_default_policy_requires_explicit_automatic_failover_opt_in(self):
        self.assertFalse(self.policy["automation"]["auto_failover_enabled"])

    def _healthy_report(self, region, healthy=True):
        return controller.RegionHealth(
            region=region, healthy=healthy, available_replicas=1 if healthy else 0,
            ready_endpoints=1 if healthy else 0, argocd_sync="Synced" if healthy else "OutOfSync",
            argocd_health="Healthy" if healthy else "Degraded", http_status=200 if healthy else None,
            marker_ok=healthy, reasons=[] if healthy else ["simulated health failure"],
        )

    def test_cutover_fails_closed_without_operator_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
            dr.store = controller.StateStore(Path(temp))
            dr.router = FakeRouter("A")
            dr.inspector = FakeInspector({"A": self._healthy_report("A"), "B": self._healthy_report("B")})
            with self.assertRaisesRegex(controller.ControllerError, "Cutover is gated"):
                dr.cutover("B", approved=False)
            self.assertEqual(dr.router.switch_calls, [])

    def test_cutover_blocks_when_candidate_region_is_unhealthy(self):
        with tempfile.TemporaryDirectory() as temp:
            dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
            dr.store = controller.StateStore(Path(temp))
            dr.router = FakeRouter("A")
            dr.inspector = FakeInspector({"A": self._healthy_report("A"), "B": self._healthy_report("B", False)})
            with self.assertRaisesRegex(controller.ControllerError, "target Region B is not healthy"):
                dr.cutover("B", approved=True)
            self.assertEqual(dr.router.switch_calls, [])
            event = json.loads(dr.store.events_path.read_text().strip())
            self.assertEqual(event["event"], "cutover_blocked_target_unhealthy")

    def test_approved_cutover_updates_state_only_after_router_switch(self):
        with tempfile.TemporaryDirectory() as temp:
            dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
            dr.store = controller.StateStore(Path(temp))
            dr.router = FakeRouter("A")
            dr.inspector = FakeInspector({"A": self._healthy_report("A"), "B": self._healthy_report("B")})
            result = dr.cutover("B", approved=True, reason="unit test")
            self.assertEqual(result["to"], "B")
            state = dr.store.read()
            self.assertEqual(state["active_region"], "B")
            self.assertEqual(state["generation"], 1)
            event = json.loads(dr.store.events_path.read_text().strip())
            self.assertEqual(event["event"], "traffic_cutover_succeeded")

    def test_failback_requires_repeated_recovery_observations(self):
        with tempfile.TemporaryDirectory() as temp:
            dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
            dr.store = controller.StateStore(Path(temp))
            dr.router = FakeRouter("B")
            dr.inspector = FakeInspector({"A": self._healthy_report("A"), "B": self._healthy_report("B")})
            with patch.object(controller.time, "sleep"):
                result = dr.failback("A", approved=True)
            self.assertEqual(result["to"], "A")
            self.assertEqual(dr.inspector.calls.count("A"), self.policy["health"]["recovery_observations"] + 1)
            # Three recovery observations plus one final target re-check at cutover.
            self.assertEqual(dr.router.active, "A")

    def test_failback_only_targets_configured_default_region(self):
        with tempfile.TemporaryDirectory() as temp:
            dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
            dr.store = controller.StateStore(Path(temp))
            dr.router = FakeRouter("A")
            with self.assertRaisesRegex(controller.ControllerError, "configured default Region A"):
                dr.failback("B", approved=True)

    def test_state_store_writes_state_and_jsonl_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            store = controller.StateStore(Path(temp))
            state = {"active_region": "A", "generation": 0}
            store.write(state)
            store.event("test_event", active_region="A")
            self.assertEqual(json.loads(store.state_path.read_text()), state)
            event = json.loads(store.events_path.read_text().strip())
            self.assertEqual(event["event"], "test_event")
            self.assertEqual(event["active_region"], "A")
            self.assertIn("event_id", event)

    def test_regions_are_bidirectional_candidates(self):
        self.assertEqual(controller.other_region("A"), "B")
        self.assertEqual(controller.other_region("B"), "A")
        with self.assertRaises(controller.ControllerError):
            controller.other_region("C")

    def test_automatic_failover_must_be_enabled_in_policy_and_command(self):
        dr = controller.DRController(ROOT / "config" / "phase7-policy.json")
        with self.assertRaisesRegex(controller.ControllerError, "Automatic failover is disabled by policy"):
            dr.watch(auto_failover=True, cycles=1)



if __name__ == "__main__":
    unittest.main()
