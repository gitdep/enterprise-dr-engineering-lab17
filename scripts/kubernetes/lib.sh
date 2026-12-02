#!/usr/bin/env bash
set -Eeuo pipefail

P6_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
P6_TF_DIR="$P6_ROOT/infra/terraform/local-multiregion"
P6_DEPLOY_DIR="$P6_ROOT/deploy/kubernetes"
P6_ENV_FILE="${P6_ENV_FILE:-$P6_DEPLOY_DIR/.env}"
P6_ARGOCD_VERSION_DEFAULT="v3.6.3"

p6_die() {
  echo "ERROR: $*" >&2
  exit 1
}

p6_info() {
  printf '[p6] %s\n' "$*"
}

p6_require_commands() {
  local command_name
  for command_name in "$@"; do
    command -v "$command_name" >/dev/null 2>&1 || p6_die "Required command '$command_name' is not installed or not on PATH."
  done
}

p6_load_env() {
  if [[ -f "$P6_ENV_FILE" ]]; then
    set -a
    # This file is a local operator-controlled shell env file, not a downloaded artifact.
    # shellcheck disable=SC1090
    source "$P6_ENV_FILE"
    set +a
  fi
  P6_ARGOCD_VERSION="${P6_ARGOCD_VERSION:-$P6_ARGOCD_VERSION_DEFAULT}"
  P6_GIT_REVISION="${P6_GIT_REVISION:-main}"
}

p6_region_normalize() {
  case "${1:-}" in
    A|a|region-a) printf 'region-a' ;;
    B|b|region-b) printf 'region-b' ;;
    *) p6_die "Region must be A/region-a or B/region-b; got '${1:-<empty>}'" ;;
  esac
}

p6_kubeconfig() {
  local region
  region="$(p6_region_normalize "$1")"
  printf '%s/kubeconfig-%s' "$P6_TF_DIR" "$region"
}

p6_host_port() {
  case "$(p6_region_normalize "$1")" in
    region-a) printf '18080' ;;
    region-b) printf '28080' ;;
  esac
}

p6_kubectl() {
  local region kubeconfig
  region="$(p6_region_normalize "$1")"
  shift
  kubeconfig="$(p6_kubeconfig "$region")"
  [[ -s "$kubeconfig" ]] || p6_die "Kubeconfig not found: $kubeconfig. Run 'make p6-up' first."
  kubectl --kubeconfig "$kubeconfig" "$@"
}

p6_require_docker() {
  p6_require_commands docker
  docker info >/dev/null 2>&1 || p6_die "Docker daemon is not reachable. Start Docker Desktop first."
}

p6_require_region_cluster() {
  local region kubeconfig
  region="$(p6_region_normalize "$1")"
  kubeconfig="$(p6_kubeconfig "$region")"
  [[ -s "$kubeconfig" ]] || p6_die "Missing $region kubeconfig ($kubeconfig). Provision the clusters with 'make p6-up'."
  p6_kubectl "$region" get nodes >/dev/null 2>&1 || p6_die "Kubernetes API for $region is not reachable."
}
