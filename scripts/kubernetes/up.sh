#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_docker
p6_require_commands terraform

p6_info "Initializing Terraform local-multiregion root"
terraform -chdir="$P6_TF_DIR" init -upgrade -input=false
p6_info "Applying two kind clusters. Review the Terraform plan before confirming."
terraform -chdir="$P6_TF_DIR" apply -parallelism=1
p6_info "Clusters provisioned. Kubeconfigs are under infra/terraform/local-multiregion/."
