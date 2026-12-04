cd ~/Downloads/enterprise-dr-engineering-lab17

for c in enterprise-dr-pg-lab-pg-a-1 enterprise-dr-pg-lab-pg-b-1; do
  echo
  echo "===== TEST $c ====="

  if docker exec \
    -e PGPASSWORD=local_only_app_password \
    "$c" \
    psql -h 127.0.0.1 -p 5432 \
      -U dr_app -d dr_lab \
      -X -A -t \
      -c "SELECT current_user, current_database();"
  then
    echo "AUTH: PASS"
  else
    echo "AUTH: FAIL"
  fi
done
