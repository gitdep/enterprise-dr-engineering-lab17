#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_commands kubectl python3
p6l_load_env
p6l_require_cluster

if [[ -z "${P6_GIT_REPO_URL:-}" || "$P6_GIT_REPO_URL" == *REPLACE_ME* ]]; then
  p6l_die "Set P6_GIT_REPO_URL in deploy/kubernetes/.env to the pushed HTTPS Git repository."
fi
case "$P6_GIT_REPO_URL" in https://*) ;; *) p6l_die "P6_GIT_REPO_URL must use HTTPS; SSH deploy keys are not configured by this helper." ;; esac

p6l_info "Installing one Argo CD ${P6_ARGOCD_VERSION} instance for both logical regions"
p6l_kubectl create namespace argocd --dry-run=client -o yaml | p6l_kubectl apply -f -
p6l_kubectl apply --server-side --force-conflicts -n argocd \
  -f "https://raw.githubusercontent.com/argoproj/argo-cd/${P6_ARGOCD_VERSION}/manifests/install.yaml"
p6l_kubectl -n argocd rollout status deployment/argocd-server --timeout=300s
p6l_kubectl -n argocd rollout status deployment/argocd-repo-server --timeout=300s
p6l_kubectl -n argocd rollout status statefulset/argocd-application-controller --timeout=300s

# Optional controllers are not needed for this local exercise. Removing them
# trims background workload while keeping the API/UI, repo-server and controller.
for deployment in argocd-applicationset-controller argocd-notifications-controller argocd-dex-server; do
  if p6l_kubectl -n argocd get deployment "$deployment" >/dev/null 2>&1; then
    p6l_kubectl -n argocd scale deployment "$deployment" --replicas=0 >/dev/null
  fi
done

if [[ -n "${P6_GIT_TOKEN:-}" ]]; then
  [[ -n "${P6_GIT_USERNAME:-}" ]] || p6l_die "P6_GIT_USERNAME is required when P6_GIT_TOKEN is set."
  secret_env_file="$(mktemp)"
  chmod 600 "$secret_env_file"
  trap 'rm -f "${secret_env_file:-}"' EXIT
  P6_SECRET_URL="$P6_GIT_REPO_URL" P6_SECRET_USERNAME="$P6_GIT_USERNAME" P6_SECRET_TOKEN="$P6_GIT_TOKEN" \
    python3 - "$secret_env_file" <<'PYSECRET'
from pathlib import Path
import os, sys
values = {
    "type": "git",
    "url": os.environ["P6_SECRET_URL"],
    "username": os.environ["P6_SECRET_USERNAME"],
    "password": os.environ["P6_SECRET_TOKEN"],
}
if any("\n" in value or "\r" in value for value in values.values()):
    raise SystemExit("Repository credential values cannot contain newlines")
Path(sys.argv[1]).write_text("".join(f"{key}={value}\n" for key, value in values.items()))
PYSECRET
  p6l_kubectl -n argocd create secret generic repo-regional-gitops \
    --from-env-file="$secret_env_file" --dry-run=client -o yaml \
    | p6l_kubectl label --local -f - argocd.argoproj.io/secret-type=repository -o yaml \
    | p6l_kubectl apply -f - >/dev/null
  rm -f "$secret_env_file"
  trap - EXIT
fi

P6_GIT_REPO_URL="$P6_GIT_REPO_URL" P6_GIT_REVISION="$P6_GIT_REVISION" python3 - <<'PY' | p6l_kubectl apply -f -
import json, os, sys
repo = os.environ["P6_GIT_REPO_URL"]
revision = os.environ["P6_GIT_REVISION"]
project = {
    "apiVersion": "argoproj.io/v1alpha1", "kind": "AppProject",
    "metadata": {"name": "dr-lite", "namespace": "argocd"},
    "spec": {
        "description": "Namespace-scoped local-lite regional applications",
        "sourceRepos": [repo],
        "destinations": [
            {"namespace": "region-a", "server": "https://kubernetes.default.svc"},
            {"namespace": "region-b", "server": "https://kubernetes.default.svc"},
        ],
        "clusterResourceWhitelist": [{"group": "", "kind": "Namespace"}],
        "namespaceResourceWhitelist": [
            {"group": "", "kind": "ConfigMap"},
            {"group": "", "kind": "Service"},
            {"group": "", "kind": "ServiceAccount"},
            {"group": "apps", "kind": "Deployment"},
        ],
    },
}
apps = []
for region in ("region-a", "region-b"):
    apps.append({
        "apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
        "metadata": {"name": f"dr-{region}", "namespace": "argocd"},
        "spec": {
            "project": "dr-lite",
            "source": {"repoURL": repo, "targetRevision": revision,
                       "path": f"deploy/kubernetes-lite/apps/overlays/{region}"},
            "destination": {"server": "https://kubernetes.default.svc", "namespace": region},
            "syncPolicy": {"automated": {"prune": True, "selfHeal": True},
                           "syncOptions": ["ServerSideApply=true"]},
        },
    })
for obj in [project, *apps]:
    json.dump(obj, sys.stdout); sys.stdout.write("\n---\n")
PY

p6l_info "Waiting for both regional Applications to become Synced/Healthy"
for app in dr-region-a dr-region-b; do
  ready=NO
  for attempt in $(seq 1 60); do
    sync="$(p6l_kubectl -n argocd get application "$app" -o jsonpath='{.status.sync.status}' 2>/dev/null || true)"
    health="$(p6l_kubectl -n argocd get application "$app" -o jsonpath='{.status.health.status}' 2>/dev/null || true)"
    if [[ "$sync" == "Synced" && "$health" == "Healthy" ]]; then
      p6l_info "$app is Synced and Healthy."
      ready=YES
      break
    fi
    sleep 5
  done
  if [[ "$ready" != YES ]]; then
    p6l_kubectl -n argocd get application "$app" -o wide || true
    p6l_die "$app did not become Synced/Healthy. Check repository URL, revision, path and credentials."
  fi
done
