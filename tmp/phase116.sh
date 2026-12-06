echo "========== LOCAL MULTIREGION TERRAFORM =========="

for f in \
  infra/terraform/local-multiregion/versions.tf \
  infra/terraform/local-multiregion/main.tf \
  infra/terraform/local-multiregion/variables.tf \
  infra/terraform/local-multiregion/outputs.tf \
  infra/terraform/local-multiregion/README.md \
  infra/terraform/local-multiregion/terraform.tfvars.example \
  infra/terraform/local-lite/main.tf \
  infra/terraform/local-lite/variables.tf \
  infra/terraform/local-lite/outputs.tf \
  infra/terraform/README.md
do
  if [ -f "$f" ]; then
    echo "===== $f ====="
    sed -n '1,240p' "$f"
  fi
done

echo "========== REGION CONFIGURATION =========="

for f in \
  config/region-matrix.yaml \
  config/recovery-objectives.yaml \
  config/service-catalog.yaml \
  docs/kubernetes-multiregion/README.md
do
  echo "===== $f ====="
  sed -n '1,240p' "$f"
done
