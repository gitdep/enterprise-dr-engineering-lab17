cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh

echo "POSTGRES_USER=${POSTGRES_USER:-dr_admin}"
echo "POSTGRES_PASSWORD configured: $([[ -n "${POSTGRES_PASSWORD:-}" ]] && echo YES || echo NO)"
