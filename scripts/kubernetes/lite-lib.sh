#!/usr/bin/env bash
set -Eeuo pipefail

P6_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
P6_LITE_TF_DIR="$P6_ROOT/infra/terraform/local-lite"
P6_LITE_DEPLOY_DIR="$P6_ROOT/deploy/kubernetes-lite"
P6_LITE_KUBECONFIG="$P6_LITE_TF_DIR/kubeconfig-local"
P6_ENV_FILE="${P6_ENV_FILE:-$P6_ROOT/deploy/kubernetes/.env}"
P6_ARGOCD_VERSION_DEFAULT="v3.6.3"

p6l_die() { echo "ERROR: $*" >&2; exit 1; }
p6l_info() { printf '[p6-lite] %s\n' "$*"; }
p6l_require_commands() {
  local cmd
  for cmd in "$@"; do command -v "$cmd" >/dev/null 2>&1 || p6l_die "Required command '$cmd' is not installed or not on PATH."; done
}
p6l_load_env() {
  if [[ -f "$P6_ENV_FILE" ]]; then
    set -a
    # Operator-maintained local environment file.
    # shellcheck disable=SC1090
    source "$P6_ENV_FILE"
    set +a
  fi
  P6_ARGOCD_VERSION="${P6_ARGOCD_VERSION:-$P6_ARGOCD_VERSION_DEFAULT}"
  P6_GIT_REVISION="${P6_GIT_REVISION:-main}"
}
p6l_require_docker() {
  p6l_require_commands docker
  docker info >/dev/null 2>&1 || p6l_die "Docker daemon is not reachable. Start Docker Desktop first."
}
p6l_require_cluster() {
  [[ -s "$P6_LITE_KUBECONFIG" ]] || p6l_die "Kubeconfig missing. Run make p6-up first."
  kubectl --kubeconfig "$P6_LITE_KUBECONFIG" get nodes >/dev/null 2>&1 || p6l_die "Local Kubernetes API is not reachable."
}
p6l_kubectl() { kubectl --kubeconfig "$P6_LITE_KUBECONFIG" "$@"; }
p6l_region() {
  case "${1:-}" in A|a|region-a) printf 'region-a' ;; B|b|region-b) printf 'region-b' ;; *) p6l_die "Region must be A/region-a or B/region-b." ;; esac
}
p6l_port() {
  case "$(p6l_region "$1")" in region-a) printf '18080' ;; region-b) printf '28080' ;; esac
}
p6l_app() { printf 'dr-%s' "$(p6l_region "$1")"; }
