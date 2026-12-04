cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== SUSPEND3 SCRIPT STATUS ====="
git status --short -- suspend3.py
ls -lh suspend3.py

echo
echo "===== SUSPEND3 SOURCE ====="
sed -n '1,280p' suspend3.py

echo
echo "===== MAKEFILE PHASE 7 TARGETS ====="
sed -n '320,420p' Makefile

echo
echo "===== POSTGRES COMPOSE SOURCE ====="
sed -n '1,180p' deploy/postgres/compose.yaml

echo
echo "===== KAFKA COMPOSE SOURCE ====="
sed -n '1,220p' deploy/kafka/compose.yaml

echo
echo "===== LIFECYCLE RELATED FILES ====="
find scripts config tests docs -maxdepth 3 \
  -iname '*lifecycle*' -o -iname '*suspend*' -o -iname '*resume*'
