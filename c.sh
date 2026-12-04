
for c in \
  enterprise-dr-pg-lab-pg-a-1 \
  enterprise-dr-pg-lab-pg-b-1 \
  dr-kafka-a \
  dr-kafka-b \
  dr-kafka-mm2 \
  dr-kafka-ledger-db \
  dr-local-control-plane \
  kind-control-plane
do
  docker inspect --format \
'{{.Name}} id={{.Id}} entrypoint={{json .Config.Entrypoint}} cmd={{json .Config.Cmd}} stop_signal={{.Config.StopSignal}} restart={{.HostConfig.RestartPolicy.Name}}' \
  "$c"
done

