docker run --rm \
  --network none \
  --entrypoint bash \
  enterprise-dr-postgres:18.7-lab \
  -ec '
    test -x /usr/local/bin/dr-reseed-entrypoint.sh
    echo "RESEED_ENTRYPOINT=PASS"

    test -x /usr/local/bin/dr-node-entrypoint.sh
    echo "NODE_ENTRYPOINT=PASS"

    command -v pg_basebackup
    echo "PG_BASEBACKUP=PASS"
  '
