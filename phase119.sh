echo "========== KIND CLUSTER OWNERSHIP =========="

for c in dr-local-control-plane kind-control-plane; do
  echo "===== $c ====="

  docker inspect "$c" \
    --format 'Name={{.Name}} Labels={{json .Config.Labels}}'

  docker inspect "$c" \
    --format '{{range $name,$network := .NetworkSettings.Networks}}Network={{$name}} IP={{$network.IPAddress}}{{println}}{{end}}'
done

echo "========== KIND NODES =========="

kind get nodes --name dr-local
kind get nodes --name kind
