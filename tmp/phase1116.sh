cd ~/Downloads/enterprise-dr-engineering-lab17

for p in \
  infra/terraform/modules/region-host-bootstrap \
  infra/terraform/validation/phase11-3 \
  docs/phase11/11.3-region-ab-environment-provisioning.md \
  scripts/phase11/validate_region_bootstrap.sh
do
  if [ -e "$p" ]; then
    echo "STOP: target already exists: $p"
  else
    echo "OK: new path: $p"
  fi
done
