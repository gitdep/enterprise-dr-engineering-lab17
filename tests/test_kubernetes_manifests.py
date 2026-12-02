from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "deploy" / "kubernetes"
TF = ROOT / "infra" / "terraform" / "local-multiregion"
LITE = ROOT / "deploy" / "kubernetes-lite" / "apps"
LITE_TF = ROOT / "infra" / "terraform" / "local-lite"


class KubernetesManifestTests(unittest.TestCase):
    def test_base_manifests_parse_and_have_expected_objects(self):
        expected = {
            "namespace.yaml": ("v1", "Namespace"),
            "service-account.yaml": ("v1", "ServiceAccount"),
            "deployment.yaml": ("apps/v1", "Deployment"),
            "service.yaml": ("v1", "Service"),
            "kustomization.yaml": ("kustomize.config.k8s.io/v1beta1", "Kustomization"),
        }
        for filename, identity in expected.items():
            with self.subTest(filename=filename):
                manifest = yaml.safe_load((K8S / "apps" / "base" / filename).read_text())
                self.assertEqual((manifest["apiVersion"], manifest["kind"]), identity)

    def test_region_overlays_have_unique_replica_profiles_and_content(self):
        expected = {"region-a": (2, "REGION_A"), "region-b": (1, "REGION_B")}
        for region, (replicas, marker) in expected.items():
            with self.subTest(region=region):
                overlay = K8S / "apps" / "overlays" / region
                kustomization = yaml.safe_load((overlay / "kustomization.yaml").read_text())
                self.assertIn("../../base", kustomization["resources"])
                self.assertEqual(kustomization["configMapGenerator"][0]["name"], "region-site")
                patch = yaml.safe_load((overlay / "replicas-patch.yaml").read_text())
                self.assertEqual(patch["spec"]["replicas"], replicas)
                self.assertIn(marker, (overlay / "site" / "index.html").read_text())

    def test_nodeport_and_kind_host_ports_match(self):
        service = yaml.safe_load((K8S / "apps" / "base" / "service.yaml").read_text())
        self.assertEqual(service["spec"]["type"], "NodePort")
        self.assertEqual(service["spec"]["ports"][0]["nodePort"], 30080)
        terraform = (TF / "variables.tf").read_text()
        self.assertIn("host_http_port = 18080", terraform)
        self.assertIn("host_http_port = 28080", terraform)

    def test_workload_uses_restricted_security_context_and_probes(self):
        deployment = yaml.safe_load((K8S / "apps" / "base" / "deployment.yaml").read_text())
        pod = deployment["spec"]["template"]["spec"]
        container = pod["containers"][0]
        self.assertTrue(pod["automountServiceAccountToken"] is False)
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertEqual(pod["securityContext"]["seccompProfile"]["type"], "RuntimeDefault")
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
        self.assertIn("readinessProbe", container)
        self.assertIn("livenessProbe", container)


    def test_local_lite_has_one_cluster_and_two_namespace_overlays(self):
        main_tf = (LITE_TF / "main.tf").read_text()
        self.assertIn('resource "kind_cluster" "local"', main_tf)
        self.assertIn('role = "control-plane"', main_tf)
        self.assertNotIn('role = "worker"', main_tf)
        self.assertIn('host_port      = var.region_a_host_port', main_tf)
        self.assertIn('host_port      = var.region_b_host_port', main_tf)

        expected = {"region-a": (30080, "REGION_A"), "region-b": (30081, "REGION_B")}
        for region, (node_port, marker) in expected.items():
            with self.subTest(region=region):
                overlay = LITE / "overlays" / region
                kustomization = yaml.safe_load((overlay / "kustomization.yaml").read_text())
                self.assertEqual(kustomization["namespace"], region)
                self.assertIn("../../base", kustomization["resources"])
                namespace = yaml.safe_load((overlay / "namespace.yaml").read_text())
                self.assertEqual(namespace["metadata"]["name"], region)
                self.assertEqual(namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"], "restricted")
                self.assertIn(marker, (overlay / "site" / "index.html").read_text())
                if region == "region-b":
                    patch = yaml.safe_load((overlay / "nodeport-patch.yaml").read_text())
                    self.assertEqual(patch["spec"]["ports"][0]["nodePort"], node_port)

    def test_local_lite_gitops_uses_two_applications_and_one_argocd(self):
        bootstrap = (ROOT / "scripts" / "kubernetes" / "lite-gitops.sh").read_text()
        self.assertIn('for region in ("region-a", "region-b")', bootstrap)
        self.assertIn('"name": f"dr-{region}"', bootstrap)
        self.assertIn('"server": "https://kubernetes.default.svc"', bootstrap)
        self.assertIn('"namespace": region', bootstrap)
        makefile = (ROOT / "Makefile").read_text()
        self.assertRegex(makefile, r"(?m)^p6-up:\n\tbash scripts/kubernetes/lite-up\.sh$")
        self.assertRegex(makefile, r"(?m)^p6-full-up:\n\tbash scripts/kubernetes/up\.sh$")

    def test_terraform_and_argocd_versions_are_pinned(self):
        versions = (TF / "versions.tf").read_text()
        variables = (TF / "variables.tf").read_text()
        self.assertIn('version = "= 0.13.0"', versions)
        lite_versions = (LITE_TF / "versions.tf").read_text()
        self.assertIn('version = "= 0.13.0"', lite_versions)
        self.assertIn("embeds kind `v0.33.0`", (LITE_TF / "README.md").read_text())
        self.assertIn("1.17.0", versions)
        self.assertRegex(variables, r"kindest/node:v1\.37\.0@sha256:[a-f0-9]{64}")
        env_example = (K8S / ".env.example").read_text()
        self.assertIn("P6_ARGOCD_VERSION=v3.6.3", env_example)

    def test_region_cluster_topology_and_argo_sync_project_contract(self):
        main_tf = (TF / "main.tf").read_text()
        self.assertIn('for_each = var.regions', main_tf)
        self.assertIn('role = "control-plane"', main_tf)
        self.assertIn('role = "worker"', main_tf)
        bootstrap = (ROOT / "scripts" / "kubernetes" / "bootstrap-gitops.sh").read_text()
        self.assertIn('"prune": True', bootstrap)
        self.assertIn('"selfHeal": True', bootstrap)
        self.assertIn('"ServerSideApply=true"', bootstrap)
        self.assertIn('sourceRepos', bootstrap)
        self.assertIn('namespaceResourceWhitelist', bootstrap)


if __name__ == "__main__":
    unittest.main()
