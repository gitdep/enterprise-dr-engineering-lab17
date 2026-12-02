#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_docker
p6l_require_commands terraform
if [[ "${CONFIRM_P6_DESTROY:-NO}" != "YES" ]]; then
  p6l_die "Destroy removes the one local kind cluster and both regional namespaces/workloads. Re-run with CONFIRM_P6_DESTROY=YES after reviewing the impact."
fi
terraform -chdir="$P6_LITE_TF_DIR" destroy
