# 02 – Reference Architecture

## Recovery domains

- **Primary Region:** normal production traffic and authoritative writers.
- **DR Region:** warm/hot application capacity, recovered data services and independent access paths.
- **Cyber Recovery Zone:** isolated, immutable backups, PITR logs, recovery keys, clean-room compute and forensic evidence.

These are logical domains; the physical separation, provider accounts, networks and jurisdictions must be selected from the organization's risk and compliance requirements.

## Reference topology

```mermaid
flowchart TB
  U[Customers / Merchants / Partners] --> G[Global DNS / WAF / Traffic Manager]
  G --> A[Region A - Primary]
  G -. controlled failover .-> B[Region B - DR]
  subgraph A[Region A - Primary]
    A1[Ingress / API Gateway]
    A2[Kubernetes workloads]
    A3[Ledger / Payment DB writer]
    A4[Kafka / Redis / Search]
    A5[Monitoring and security agents]
    A1 --> A2 --> A3
    A2 --> A4
  end
  subgraph B[Region B - DR]
    B1[Ingress / API Gateway]
    B2[Warm Kubernetes workloads]
    B3[Database standby / quorum replicas]
    B4[Kafka recovery / cache rebuild]
    B5[Independent monitoring and access]
    B1 --> B2 --> B3
    B2 --> B4
  end
  A3 <-->|engine-specific replication| B3
  A4 <-->|replicate / archive / replay| B4
  A5 --> O[Independent Operations Control]
  B5 --> O
  A --> V[Isolated Cyber Recovery Vault]
  B --> V
```

## Design rules

1. Define a consistency boundary per financial aggregate (account, wallet, payment intent, settlement batch).
2. Prefer a single authoritative writer per consistency boundary unless a consensus database or partitioned ownership model explicitly supports multi-region writes.
3. Keep application stateless where possible; externalize durable state.
4. Keep DR artifacts, secrets, certificates, policies and images available independently of Primary.
5. Use separate recovery accounts/projects and immutable backup controls.
6. Reserve enough quota, IP capacity, database throughput, PSP quota and GPU capacity for the agreed MBCO.
7. Avoid a shared control-plane dependency that can disable both regions.
8. Design failback before production go-live.

## Deployment patterns

| Workload | Candidate pattern | Main trade-off |
|---|---|---|
| Stateless customer APIs | Active-active app / regional routing | Requires compatible state and rate limiting |
| Ledger | Single writer + hot standby or quorum database | Correctness vs cross-region latency/availability |
| Payment orchestration | Active app + durable transaction state | Unknown external outcomes require inquiry/reconciliation |
| Fraud | Active-active rules/model replicas with risk fallback | Model freshness and fail-open/closed policy |
| Redis cache | Rebuild or replicate selected state | Cache freshness vs recovery complexity |
| Kafka | Independent clusters + controlled replication/replay | Ordering, offsets, duplicates and ownership |
| Analytics | Pilot light / restore and replay | Longer RTO acceptable |
| AI inference | Warm regional serving + approved fallback | GPU quota, model warm-up and data residency |

## Failure-domain assumptions

Document what happens when each of the following fails independently and in combination: node, AZ, Region, inter-region network, database leader, quorum member, KMS/HSM, identity provider, DNS, registry, Kafka cluster, PSP/bank connection, model provider and operator credentials.
