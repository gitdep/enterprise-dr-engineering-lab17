#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands kubectl python3
p6_load_env

REGION="$(p6_region_normalize "${1:-}")"
KUBECONFIG="$(p6_kubeconfig "$REGION")"
[[ -s "$KUBECONFIG" ]] || p6_die "Missing kubeconfig: $KUBECONFIG. Run make p6-up first."

if [[ -z "${P6_GIT_REPO_URL:-}" || "$P6_GIT_REPO_URL" == *REPLACE_ME* ]]; then
  p6_die "Set P6_GIT_REPO_URL in deploy/kubernetes/.env to the pushed Git repository URL, then rerun. Argo CD cannot sync directly from this local filesystem."
fi
case "$P6_GIT_REPO_URL" in
  https://*) ;;
  *) p6_die "P6_GIT_REPO_URL must be an HTTPS Git URL. This bootstrap helper does not configure SSH deploy keys." ;;
esac

APP_PATH="deploy/kubernetes/apps/overlays/$REGION"
APP_NAME="dr-$REGION"

p6_info "Installing Argo CD $P6_ARGOCD_VERSION into $REGION (single-instance local-lab profile)"
kubectl --kubeconfig "$KUBECONFIG" create namespace argocd --dry-run=client -o yaml \
  | kubectl --kubeconfig "$KUBECONFIG" apply -f -
kubectl --kubeconfig "$KUBECONFIG" apply --server-side --force-conflicts \
  -n argocd -f "https://raw.githubusercontent.com/argoproj/argo-cd/${P6_ARGOCD_VERSION}/manifests/install.yaml"

p6_info "Waiting for Argo CD API/repo components"
kubectl --kubeconfig "$KUBECONFIG" -n argocd wait --for=condition=Available deployment/argocd-server --timeout=300s
kubectl --kubeconfig "$KUBECONFIG" -n argocd wait --for=condition=Available deployment/argocd-repo-server --timeout=300s
kubectl --kubeconfig "$KUBECONFIG" -n argocd wait --for=jsonpath='{.status.readyReplicas}'=1 statefulset/argocd-application-controller --timeout=300s

if [[ -n "${P6_GIT_TOKEN:-}" ]]; then
  [[ -n "${P6_GIT_USERNAME:-}" ]] || p6_die "P6_GIT_USERNAME is required when P6_GIT_TOKEN is set."
  p6_info "Creating Argo CD repository credential Secret in $REGION (credentials are not printed)"
  secret_env_file="$(mktemp)"
  chmod 600 "$secret_env_file"
  trap 'rm -f "${secret_env_file:-}"' EXIT
  P6_SECRET_URL="$P6_GIT_REPO_URL" P6_SECRET_USERNAME="$P6_GIT_USERNAME" P6_SECRET_TOKEN="$P6_GIT_TOKEN" \
    python3 - "$secret_env_file" <<'PYSECRET'
from pathlib import Path
import os
import sys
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
  kubectl --kubeconfig "$KUBECONFIG" -n argocd create secret generic "repo-${REGION}" \
    --from-env-file="$secret_env_file" --dry-run=client -o yaml \
    | kubectl --kubeconfig "$KUBECONFIG" label --local -f - \
        argocd.argoproj.io/secret-type=repository -o yaml \
    | kubectl --kubeconfig "$KUBECONFIG" apply -f - >/dev/null
  rm -f "$secret_env_file"
  trap - EXIT
fi

p6_info "Applying a scoped AppProject and the $APP_NAME Application"
P6_REGION="$REGION" P6_APP_NAME="$APP_NAME" P6_APP_PATH="$APP_PATH" \
P6_GIT_REPO_URL="$P6_GIT_REPO_URL" P6_GIT_REVISION="$P6_GIT_REVISION" \
python3 - <<'PY' | kubectl --kubeconfig "$KUBECONFIG" apply -f -
import json
import os
import sys

region = os.environ["P6_REGION"]
app_name = os.environ["P6_APP_NAME"]
app_path = os.environ["P6_APP_PATH"]
repo_url = os.environ["P6_GIT_REPO_URL"]
revision = os.environ["P6_GIT_REVISION"]
project_name = "dr-apps"

project = {
    "apiVersion": "argoproj.io/v1alpha1",
    "kind": "AppProject",
    "metadata": {"name": project_name, "namespace": "argocd"},
    "spec": {
        "description": f"Restricted application project for {region}",
        "sourceRepos": [repo_url],
        "destinations": [
            {"namespace": "dr-demo", "server": "https://kubernetes.default.svc"}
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

application = {
    "apiVersion": "argoproj.io/v1alpha1",
    "kind": "Application",
    "metadata": {"name": app_name, "namespace": "argocd"},
    "spec": {
        "project": project_name,
        "source": {"repoURL": repo_url, "targetRevision": revision, "path": app_path},
        "destination": {
            "server": "https://kubernetes.default.svc",
            "namespace": "dr-demo",
        },
        "syncPolicy": {
            "automated": {"prune": True, "selfHeal": True},
            "syncOptions": ["ServerSideApply=true"],
        },
    },
}

json.dump(project, sys.stdout)
sys.stdout.write("\n---\n")
json.dump(application, sys.stdout)
sys.stdout.write("\n")
PY

p6_info "Waiting for initial Argo CD sync/health (up to 5 minutes)"
for attempt in $(seq 1 60); do
  sync_status="$(kubectl --kubeconfig "$KUBECONFIG" -n argocd get application "$APP_NAME" -o jsonpath='{.status.sync.status}' 2>/dev/null || true)"
  health_status="$(kubectl --kubeconfig "$KUBECONFIG" -n argocd get application "$APP_NAME" -o jsonpath='{.status.health.status}' 2>/dev/null || true)"
  if [[ "$sync_status" == "Synced" && "$health_status" == "Healthy" ]]; then
    p6_info "$APP_NAME is Synced and Healthy."
    exit 0
  fi
  sleep 5
done
kubectl --kubeconfig "$KUBECONFIG" -n argocd get application "$APP_NAME" -o wide || true
kubectl --kubeconfig "$KUBECONFIG" -n argocd describe application "$APP_NAME" || true
p6_die "$APP_NAME did not become Synced/Healthy. Check Git URL, branch, path and repository credentials."
