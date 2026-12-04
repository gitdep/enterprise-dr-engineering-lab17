PYTHON ?= python3
HOME_DIR ?= .dr-lab

.PHONY: install init demo test lint status clean
install:
	$(PYTHON) -m pip install -e .

init:
	PYTHONPATH=src $(PYTHON) -m dr_lab --home $(HOME_DIR) init

demo:
	PYTHONPATH=src $(PYTHON) -m dr_lab --home $(HOME_DIR) demo --reset

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

status:
	PYTHONPATH=src $(PYTHON) -m dr_lab --home $(HOME_DIR) status

clean:
	@echo "This removes only the local lab workspace: $(HOME_DIR)"
	rm -rf $(HOME_DIR)


# Phase 2: PostgreSQL native physical streaming-replication DR lab.
PG_SERVICE ?= pg-a
PG_FROM ?= alice
PG_TO ?= merchant
PG_AMOUNT_MINOR ?= 12500
PG_IDEMPOTENCY_KEY ?= manual-$(shell date -u +%Y%m%dT%H%M%SZ)
PG_MAX_LAG_BYTES ?= 0

.PHONY: pg-up pg-down pg-reset pg-status pg-lag pg-wait-catchup pg-write pg-validate pg-failover pg-failback-prepare pg-failback-cutover pg-reseed-a pg-reseed-b pg-test
pg-up:
	bash scripts/postgres/up.sh

pg-down:
	bash scripts/postgres/down.sh

pg-reset:
	CONFIRM_RESET=$(CONFIRM_RESET) bash scripts/postgres/reset.sh

pg-status:
	bash scripts/postgres/status.sh

pg-lag:
	bash scripts/postgres/lag.sh

pg-wait-catchup:
	bash scripts/postgres/wait-catchup.sh $(WAIT_SECONDS)

pg-write:
	bash scripts/postgres/write-transfer.sh $(PG_SERVICE) $(PG_FROM) $(PG_TO) $(PG_AMOUNT_MINOR) $(PG_IDEMPOTENCY_KEY)

pg-validate:
	bash scripts/postgres/validate-ledger.sh $(PG_SERVICE)

pg-failover:
	CONFIRM_WRITE_FREEZE=$(CONFIRM_WRITE_FREEZE) bash scripts/postgres/failover.sh $(PG_MAX_LAG_BYTES)

pg-failback-prepare:
	bash scripts/postgres/failback-prepare.sh

pg-failback-cutover:
	CONFIRM_WRITE_FREEZE=$(CONFIRM_WRITE_FREEZE) bash scripts/postgres/failback-cutover.sh

pg-reseed-b:
	CONFIRM_RESEED_B=$(CONFIRM_RESEED_B) bash scripts/postgres/reseed-b.sh

pg-reseed-a:
	CONFIRM_RESEED_A=$(CONFIRM_RESEED_A) bash scripts/postgres/reseed-a.sh

pg-test:
	bash scripts/postgres/test-lifecycle.sh

# Phase 3: three-node PostgreSQL synchronous quorum, host-fencing simulator,
# timeline rewire, pg_rewind, failover and controlled failback.
PGQ_NODE ?= pg-a
PGQ_TARGET ?= pg-b
PGQ_FENCED ?= pg-a
PGQ_SOURCE ?= pg-b
PGQ_SLOT ?= region_c_from_b_slot
PGQ_FROM ?= alice
PGQ_TO ?= merchant
PGQ_AMOUNT_MINOR ?= 12500
PGQ_IDEMPOTENCY_KEY ?= phase3-$(shell date -u +%Y%m%dT%H%M%SZ)

.PHONY: pgq-up pgq-reset pgq-status pgq-lag pgq-wait-quorum pgq-wait-catchup pgq-write pgq-validate pgq-fence pgq-promote pgq-rewire pgq-rewind-old-primary pgq-enable-writes pgq-failback-prepare pgq-test pgq-validate-topology
pgq-up:
	bash scripts/postgres-quorum/up.sh

pgq-reset:
	CONFIRM_RESET=$(CONFIRM_RESET) bash scripts/postgres-quorum/reset.sh

pgq-status:
	bash scripts/postgres-quorum/status.sh

pgq-lag:
	bash scripts/postgres-quorum/lag.sh

pgq-wait-quorum:
	bash scripts/postgres-quorum/wait-quorum.sh $(PGQ_NODE) $(REQUIRED_STANDBYS) $(WAIT_SECONDS)

pgq-wait-catchup:
	bash scripts/postgres-quorum/wait-catchup.sh $(PGQ_SOURCE) $(PGQ_TARGET) $(WAIT_SECONDS)

pgq-write:
	bash scripts/postgres-quorum/write-transfer.sh $(PGQ_NODE) $(PGQ_FROM) $(PGQ_TO) $(PGQ_AMOUNT_MINOR) $(PGQ_IDEMPOTENCY_KEY)

pgq-validate:
	bash scripts/postgres-quorum/validate-ledger.sh $(PGQ_NODE)

pgq-fence:
	bash scripts/postgres-quorum/fence-primary.sh $(PGQ_NODE)

pgq-promote:
	bash scripts/postgres-quorum/promote.sh $(PGQ_TARGET) $(PGQ_FENCED)

pgq-rewire:
	bash scripts/postgres-quorum/rewire-standby.sh $(PGQ_TARGET) $(PGQ_SOURCE) $(PGQ_SLOT)

pgq-rewind-old-primary:
	bash scripts/postgres-quorum/rewind-old-primary.sh $(PGQ_TARGET) $(PGQ_SOURCE)

pgq-enable-writes:
	bash scripts/postgres-quorum/enable-writes.sh $(PGQ_NODE)

pgq-failback-prepare:
	bash scripts/postgres-quorum/failback-prepare.sh

pgq-validate-topology:
	bash scripts/postgres-quorum/validate-topology.sh

pgq-test:
	bash scripts/postgres-quorum/test-lifecycle.sh

.PHONY: pgq-enable-quorum
pgq-enable-quorum:
	bash scripts/postgres-quorum/enable-quorum.sh $(PGQ_NODE)

.PHONY: pgq-verify-sync-policy
pgq-verify-sync-policy:
	bash scripts/postgres-quorum/verify-sync-policy.sh $(PGQ_NODE)

.PHONY: pgq-reseed-old-primary
pgq-reseed-old-primary:
	bash scripts/postgres-quorum/reseed-old-primary.sh $(PGQ_TARGET) $(PGQ_SOURCE)

# Phase 4: Patroni + etcd v3 DCS + HAProxy automated failover.
P4_CLIENT_NODE ?= patroni-a
P4_MARKER ?= phase4-manual-$(shell date -u +%Y%m%dT%H%M%SZ)
P4_FROM ?= alice
P4_TO ?= merchant
P4_AMOUNT_MINOR ?= 12500

.PHONY: p4-up p4-down p4-reset p4-status p4-write p4-test
p4-up:
	bash scripts/patroni/up.sh

p4-down:
	bash scripts/patroni/down.sh

p4-reset:
	CONFIRM_RESET=$(CONFIRM_RESET) bash scripts/patroni/reset.sh

p4-status:
	bash scripts/patroni/status.sh

p4-write:
	P4_CLIENT_NODE=$(P4_CLIENT_NODE) P4_MARKER=$(P4_MARKER) P4_FROM=$(P4_FROM) P4_TO=$(P4_TO) P4_AMOUNT_MINOR=$(P4_AMOUNT_MINOR) bash scripts/patroni/write-probe.sh

p4-test:
	bash scripts/patroni/test-lifecycle.sh

.PHONY: p4-switchover
p4-switchover:
	P4_LEADER=$(P4_LEADER) P4_CANDIDATE=$(P4_CANDIDATE) P4_RUNNER=$(P4_RUNNER) bash scripts/patroni/switchover.sh

.PHONY: p4-enable-sync
p4-enable-sync:
	P4_RUNNER=$(P4_RUNNER) bash scripts/patroni/enable-sync-policy.sh

.PHONY: p4-validate
p4-validate:
	P4_CLIENT_NODE=$(P4_CLIENT_NODE) bash scripts/patroni/validate-ledger.sh

# Phase 5: Apache Kafka multi-region replication, event replay, offsets and idempotent sink.
P5_REGION ?= A
P5_COUNT ?= 1
P5_ACCOUNT_ID ?= alice
P5_AMOUNT_MINOR ?= 12500
P5_CURRENCY ?= VND
P5_GROUP_ID ?= dr-ledger-consumer
P5_MAX_MESSAGES ?= 0
P5_IDLE_TIMEOUT_SEC ?= 0
P5_REPLAY_MODE ?= earliest
P5_EXECUTE ?= 0
P5_SHIFT_BY ?=
P5_TOPIC ?=
P5_IDEMPOTENCY_KEY ?=
P5_CONFIRM_B_WRITES ?= NO
P5_SESSION_TIMEOUT_MS ?= 15000
P5_CRASH_AFTER_DB_COMMIT ?= 0
P5A_RUN_ID ?=
P5B_RUN_ID ?=
P5B_AMOUNT_MINOR ?= 12500
P5B_CURRENCY ?= VND
P5B_ACCOUNT_ID ?= p5b-crash-recovery
P5C_RUN_ID ?=
P5C_CONFIRM_B_FENCED ?= NO
P5C_EVENT_COUNT ?= 6
P5C_B_PREFIX_COUNT ?= 2
P5C_RETURN_EVENT_COUNT ?= 2
P5C_CATCHUP_TIMEOUT_SEC ?= 120
P5C_OFFSET_SYNC_TIMEOUT_SEC ?= 90
P5C_AMOUNT_MINOR ?= 12500
P5C_CURRENCY ?= VND
P5A_RATE_PER_SEC ?= 5
P5A_WARMUP_SEC ?= 8
P5A_OUTAGE_SEC ?= 12
P5A_MAX_PRODUCER_SEC ?= 600
P5A_CATCHUP_TIMEOUT_SEC ?= 120

.PHONY: p5-up p5-down p5-reset p5-status p5-init p5-write p5-consume p5-verify p5-replay p5-test p5a-lag-test p5b-crash-recovery-test p5c-controlled-failback-test
p5-up:
	bash scripts/kafka/up.sh

p5-down:
	bash scripts/kafka/down.sh

p5-reset:
	CONFIRM_RESET=$(CONFIRM_RESET) bash scripts/kafka/reset.sh

p5-status:
	P5_REGION=$(P5_REGION) bash scripts/kafka/status.sh

p5-init:
	bash scripts/kafka/init-topics.sh

p5-write:
	P5_REGION=$(P5_REGION) P5_COUNT=$(P5_COUNT) P5_ACCOUNT_ID=$(P5_ACCOUNT_ID) P5_AMOUNT_MINOR=$(P5_AMOUNT_MINOR) P5_CURRENCY=$(P5_CURRENCY) P5_IDEMPOTENCY_KEY='$(P5_IDEMPOTENCY_KEY)' P5_CONFIRM_B_WRITES=$(P5_CONFIRM_B_WRITES) bash scripts/kafka/write-event.sh

p5-consume:
	P5_REGION=$(P5_REGION) P5_GROUP_ID=$(P5_GROUP_ID) P5_MAX_MESSAGES=$(P5_MAX_MESSAGES) P5_IDLE_TIMEOUT_SEC=$(P5_IDLE_TIMEOUT_SEC) P5_TOPIC='$(P5_TOPIC)' P5_SESSION_TIMEOUT_MS=$(P5_SESSION_TIMEOUT_MS) P5_CRASH_AFTER_DB_COMMIT=$(P5_CRASH_AFTER_DB_COMMIT) bash scripts/kafka/consume.sh

p5-verify:
	bash scripts/kafka/verify.sh

p5-replay:
	P5_REGION=$(P5_REGION) P5_GROUP_ID=$(P5_GROUP_ID) P5_REPLAY_MODE=$(P5_REPLAY_MODE) P5_EXECUTE=$(P5_EXECUTE) P5_SHIFT_BY='$(P5_SHIFT_BY)' P5_TOPIC='$(P5_TOPIC)' bash scripts/kafka/replay.sh

p5-test:
	bash scripts/kafka/test-lifecycle.sh

# Phase 5A: controlled MM2 outage, sequence-level lag and observed RPO/catch-up.
p5a-lag-test:
	P5A_RUN_ID='$(P5A_RUN_ID)' P5A_RATE_PER_SEC=$(P5A_RATE_PER_SEC) P5A_WARMUP_SEC=$(P5A_WARMUP_SEC) P5A_OUTAGE_SEC=$(P5A_OUTAGE_SEC) P5A_MAX_PRODUCER_SEC=$(P5A_MAX_PRODUCER_SEC) P5A_CATCHUP_TIMEOUT_SEC=$(P5A_CATCHUP_TIMEOUT_SEC) bash scripts/kafka/replication-lag-test.sh

# Phase 5B: abrupt consumer crash after PostgreSQL commit but before Kafka offset commit.
p5b-crash-recovery-test:
	P5B_RUN_ID='$(P5B_RUN_ID)' P5B_AMOUNT_MINOR=$(P5B_AMOUNT_MINOR) P5B_CURRENCY=$(P5B_CURRENCY) P5B_ACCOUNT_ID='$(P5B_ACCOUNT_ID)' bash scripts/kafka/consumer-crash-recovery-test.sh


# Phase 5C: controlled B->A reverse replication, translated group offset takeover,
# then A->B replication restoration. Requires an explicit Region B write-fence confirmation.
p5c-controlled-failback-test:
	P5C_RUN_ID='$(P5C_RUN_ID)' P5C_CONFIRM_B_FENCED=$(P5C_CONFIRM_B_FENCED) P5C_EVENT_COUNT=$(P5C_EVENT_COUNT) P5C_B_PREFIX_COUNT=$(P5C_B_PREFIX_COUNT) P5C_RETURN_EVENT_COUNT=$(P5C_RETURN_EVENT_COUNT) P5C_CATCHUP_TIMEOUT_SEC=$(P5C_CATCHUP_TIMEOUT_SEC) P5C_OFFSET_SYNC_TIMEOUT_SEC=$(P5C_OFFSET_SYNC_TIMEOUT_SEC) P5C_AMOUNT_MINOR=$(P5C_AMOUNT_MINOR) P5C_CURRENCY=$(P5C_CURRENCY) bash scripts/kafka/controlled-failback-test.sh

# Phase 6: default local-lite profile for resource-constrained laptops (one cluster,
# two region namespaces, one Argo CD). The original independent two-cluster profile
# remains available through the explicit p6-full-* targets.
P6_REGION ?= all
P6_DR_REGION ?= B
P6_FAILBACK_REGION ?= A
P6_UI_REGION ?= A
P6_DESTROY_CONFIRM ?= NO

.PHONY: p6-validate p6-up p6-down p6-gitops p6-status p6-smoke p6-argocd-ui p6-dr-readiness p6-failback-readiness
.PHONY: p6-full-up p6-full-down p6-full-gitops p6-full-status p6-full-smoke p6-full-argocd-ui p6-full-dr-readiness p6-full-failback-readiness
p6-validate:
	bash scripts/kubernetes/validate.sh

# Lightweight M1/MacBook profile.
p6-up:
	bash scripts/kubernetes/lite-up.sh

p6-down:
	CONFIRM_P6_DESTROY=$(P6_DESTROY_CONFIRM) bash scripts/kubernetes/lite-down.sh

p6-gitops:
	bash scripts/kubernetes/lite-gitops.sh

p6-status:
	bash scripts/kubernetes/lite-status.sh

p6-smoke:
	bash scripts/kubernetes/lite-smoke.sh

p6-argocd-ui:
	bash scripts/kubernetes/lite-argocd-ui.sh

p6-dr-readiness:
	bash scripts/kubernetes/lite-readiness.sh $(P6_DR_REGION)

p6-failback-readiness:
	bash scripts/kubernetes/lite-readiness.sh $(P6_FAILBACK_REGION)

# Full local multi-cluster profile (four kind node containers, two Argo CD stacks).
p6-full-up:
	bash scripts/kubernetes/up.sh

p6-full-down:
	CONFIRM_P6_DESTROY=$(P6_DESTROY_CONFIRM) bash scripts/kubernetes/down.sh

p6-full-gitops:
	bash scripts/kubernetes/gitops.sh $(P6_REGION)

p6-full-status:
	bash scripts/kubernetes/status.sh

p6-full-smoke:
	bash scripts/kubernetes/smoke.sh

p6-full-argocd-ui:
	bash scripts/kubernetes/argocd-ui.sh $(P6_UI_REGION)

p6-full-dr-readiness:
	bash scripts/kubernetes/dr-readiness.sh $(P6_DR_REGION)

p6-full-failback-readiness:
	bash scripts/kubernetes/dr-readiness.sh $(P6_FAILBACK_REGION)

# Phase 7: local regional health controller, guarded NGINX cutover and failback.
P7_TARGET ?= B
P7_FAILBACK_TARGET ?= A
P7_APPROVE ?= NO
P7_AUTO_FAILOVER ?= NO
P7_CYCLES ?= 0
P7_INTERVAL ?=
.PHONY: p7-validate p7-test p7-bootstrap p7-status p7-plan p7-cutover p7-failback p7-watch
p7-validate:
	bash scripts/phase7/validate.sh

p7-test:
	python3 -m unittest discover -s tests -p 'test_phase7_*.py' -v

p7-bootstrap:
	bash scripts/phase7/bootstrap-router.sh

p7-status:
	python3 scripts/phase7/controller.py status

p7-plan:
	python3 scripts/phase7/controller.py plan

p7-cutover:
	python3 scripts/phase7/controller.py cutover --target $(P7_TARGET) $(if $(filter YES yes true 1,$(P7_APPROVE)),--approve,)

p7-failback:
	python3 scripts/phase7/controller.py failback --target $(P7_FAILBACK_TARGET) $(if $(filter YES yes true 1,$(P7_APPROVE)),--approve,)

p7-watch:
	python3 scripts/phase7/controller.py watch $(if $(filter YES yes true 1,$(P7_AUTO_FAILOVER)),--auto-failover,) --cycles $(P7_CYCLES) $(if $(P7_INTERVAL),--interval $(P7_INTERVAL),)

# Phase 7.3: human-gated cross-layer orchestration (HTTP + PostgreSQL + Kafka).
P7X_TARGET ?= B
P7X_APPROVE ?= NO
P7X_DIRECTION ?=
P7X_CONFIRM_SOURCE_FROZEN ?= NO
P7X_CONFIRM_CONSUMER_STOPPED ?= NO
P7X_DB_REGION ?= A
P7X_KAFKA_REGION ?= $(P7X_DB_REGION)
P7X_RUN_ID ?=
P7X_GROUP_ID ?= dr-p7x-integrated-ledger
P7X_TOPICS ?=
P7X_IDLE_TIMEOUT_SEC ?= 5
P7X_MAX_MESSAGES ?= 0
P7X_PRODUCE_PROBE ?= YES
P7X_REPLICATION_WAIT_SEC ?= 120
.PHONY: p7x-status p7x-plan p7x-db-init p7x-kafka-direction p7x-consume p7x-commit

p7x-status:
	python3 scripts/phase7/orchestrator.py status

p7x-plan:
	python3 scripts/phase7/orchestrator.py plan --target $(P7X_TARGET)

p7x-db-init:
	P7X_REPLICATION_WAIT_SEC=$(P7X_REPLICATION_WAIT_SEC) bash scripts/phase7/install-kafka-schema.sh

p7x-kafka-direction:
	P7X_DIRECTION=$(P7X_DIRECTION) P7X_CONFIRM_SOURCE_FROZEN=$(P7X_CONFIRM_SOURCE_FROZEN) P7X_CONFIRM_CONSUMER_STOPPED=$(P7X_CONFIRM_CONSUMER_STOPPED) bash scripts/phase7/set-kafka-direction.sh

p7x-consume:
	P7X_DB_REGION=$(P7X_DB_REGION) P7X_KAFKA_REGION=$(P7X_KAFKA_REGION) P7X_RUN_ID='$(P7X_RUN_ID)' P7X_GROUP_ID='$(P7X_GROUP_ID)' P7X_TOPICS='$(P7X_TOPICS)' P7X_IDLE_TIMEOUT_SEC=$(P7X_IDLE_TIMEOUT_SEC) P7X_MAX_MESSAGES=$(P7X_MAX_MESSAGES) P7X_PRODUCE_PROBE=$(P7X_PRODUCE_PROBE) bash scripts/phase7/consume-integrated.sh

p7x-commit:
	python3 scripts/phase7/orchestrator.py commit --target $(P7X_TARGET) $(if $(filter YES yes true 1,$(P7X_APPROVE)),--approve,)
