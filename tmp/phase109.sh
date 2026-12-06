docker run --rm \
  --network none \
  --entrypoint /bin/sh \
  dr-production-phase10-postgres-tools:18.7-lab \
  -c '
    echo "===== INSTALLED PACKAGES ====="
    dpkg-query -W -f="${Package} ${Version}\n" \
      postgresql-client-18 postgresql-18 2>&1 || true

    echo "===== POSTGRESQL BINARIES ====="
    for name in pg_ctl postgres initdb pg_verifybackup; do
      path="/usr/lib/postgresql/18/bin/$name"
      if [ -x "$path" ]; then
        echo "FOUND: $path"
        "$path" --version
      else
        echo "MISSING: $path"
      fi
    done

    echo "===== PATH ====="
    echo "$PATH"
  '
