#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands bash python3
cd "$P6_ROOT"

p6_info "Checking Kubernetes shell scripts"
for file in "$P6_ROOT"/scripts/kubernetes/*.sh; do
  bash -n "$file"
done

p6_info "Checking YAML contracts and Kustomize overlay files"
python3 - <<'PY'
from pathlib import Path
import yaml

root = Path.cwd()
base = root / "deploy/kubernetes/apps/base"
for manifest_root in (root / "deploy/kubernetes/apps", root / "deploy/kubernetes-lite/apps"):
    for path in sorted(manifest_root.rglob("*.yaml")):
        list(yaml.safe_load_all(path.read_text()))
for region, expected in (("region-a", 2), ("region-b", 1)):
    overlay = root / "deploy/kubernetes/apps/overlays" / region
    kustomization = yaml.safe_load((overlay / "kustomization.yaml").read_text())
    assert "../../base" in kustomization["resources"], region
    generator = kustomization["configMapGenerator"][0]
    assert generator["name"] == "region-site", region
    assert (overlay / "site/index.html").is_file(), region
    patch = yaml.safe_load((overlay / "replicas-patch.yaml").read_text())
    assert patch["spec"]["replicas"] == expected, region

service = yaml.safe_load((base / "service.yaml").read_text())
assert service["spec"]["type"] == "NodePort"
assert service["spec"]["ports"][0]["nodePort"] == 30080

lite_root = root / "deploy/kubernetes-lite/apps"
for region, expected_nodeport, expected_replicas in (
    ("region-a", 30080, 1), ("region-b", 30081, 1)
):
    overlay = lite_root / "overlays" / region
    kustomization = yaml.safe_load((overlay / "kustomization.yaml").read_text())
    assert kustomization["namespace"] == region
    assert "../../base" in kustomization["resources"]
    assert (overlay / "namespace.yaml").is_file()
    assert (overlay / "site/index.html").is_file()
    replica_patch = yaml.safe_load((overlay / "replicas-patch.yaml").read_text())
    assert replica_patch["spec"]["replicas"] == expected_replicas
    if region == "region-b":
        port_patch = yaml.safe_load((overlay / "nodeport-patch.yaml").read_text())
        assert port_patch["spec"]["ports"][0]["nodePort"] == expected_nodeport

lite_base_service = yaml.safe_load((lite_root / "base/service.yaml").read_text())
assert lite_base_service["spec"]["ports"][0]["nodePort"] == 30080
print("Kubernetes YAML/Kustomize source checks (full + local-lite): PASS")
PY

if command -v terraform >/dev/null 2>&1; then
  p6_info "Running Terraform formatting and validation"
  terraform -chdir="$P6_TF_DIR" fmt -check -recursive
  terraform -chdir="$P6_TF_DIR" init -backend=false -input=false
  terraform -chdir="$P6_TF_DIR" validate
  terraform -chdir="$P6_ROOT/infra/terraform/local-lite" fmt -check -recursive
  terraform -chdir="$P6_ROOT/infra/terraform/local-lite" init -backend=false -input=false
  terraform -chdir="$P6_ROOT/infra/terraform/local-lite" validate
else
  echo "SKIP: terraform is not installed; Terraform validation will run in CI/on the workstation."
fi

if command -v kubectl >/dev/null 2>&1; then
  p6_info "Rendering both Kustomize overlays"
  kubectl kustomize "$P6_DEPLOY_DIR/apps/overlays/region-a" >/dev/null
  kubectl kustomize "$P6_DEPLOY_DIR/apps/overlays/region-b" >/dev/null
  kubectl kustomize "$P6_ROOT/deploy/kubernetes-lite/apps/overlays/region-a" >/dev/null
  kubectl kustomize "$P6_ROOT/deploy/kubernetes-lite/apps/overlays/region-b" >/dev/null
else
  echo "SKIP: kubectl is not installed; Kustomize rendering will run in CI/on the workstation."
fi

p6_info "Phase 6 static validation complete"
