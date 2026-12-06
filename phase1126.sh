cd ~/Downloads/enterprise-dr-engineering-lab17

echo "========== EXISTING MULTIPASS VMS =========="
multipass list

echo "========== CREATE REGION B =========="
bash scripts/phase11/provision_multipass_region.sh region-b
