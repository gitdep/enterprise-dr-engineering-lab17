#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_docker
p6_require_commands terraform

if [[ "${CONFIRM_P6_DESTROY:-NO}" != "YES" ]]; then
  p6_die "Destroy removes both kind clusters and every workload inside them. Re-run with CONFIRM_P6_DESTROY=YES after reviewing the impact."
fi
terraform -chdir="$P6_TF_DIR" destroy
