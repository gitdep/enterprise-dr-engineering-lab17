echo "========== ALL KUBERNETES CONTEXTS =========="

kubectl config get-contexts

for ctx in $(kubectl config get-contexts -o name); do
  echo "===== CONTEXT: $ctx ====="
  kubectl --context "$ctx" get nodes -o wide
  kubectl --context "$ctx" get namespaces
done

echo "========== PHASE 9 AUTHORITY IMPLEMENTATION =========="

for f in \
  scripts/phase9/models.py \
  scripts/phase9/store.py \
  scripts/phase9/fencing.py \
  scripts/phase9/controller.py \
  scripts/phase9/exercise.py \
  scripts/phase9/sql/001_writer_fencing.sql
do
  echo "===== $f ====="
  sed -n '1,260p' "$f"
done

echo "========== MACHINE RESOURCES =========="

sysctl -n hw.memsize
docker info --format 'Docker CPUs={{.NCPU}} Memory={{.MemTotal}}'
docker stats --no-stream
