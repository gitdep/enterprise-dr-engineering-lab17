# 09 – AI Platform and Agent Runtime DR

## AI assets to protect

- Model registry metadata and approvals.
- Model weights, tokenizer, adapters and quantization artifacts.
- Container images, CUDA/driver/runtime compatibility matrix.
- Inference configuration, safety policy and routing rules.
- Embedding models and vector indexes/snapshots.
- Feature store snapshots and feature definitions.
- RAG source versions, metadata and access policies.
- Agent workflow definitions, checkpoints and durable state.
- Tool/MCP identities, permissions and audit logs.
- Evaluation datasets, results and model release evidence.

## Recovery patterns

| Workload | Candidate recovery pattern | Validation |
|---|---|---|
| LLM gateway | Multi-region stateless app | Routing, policy and quota |
| Fraud inference | Warm serving + deterministic fallback | Model version, p99, risk thresholds |
| General LLM serving | Warm GPU pool / external approved provider | GPU quota, warm-up, data residency |
| Model registry | Replicated metadata + immutable artifact copy | Digest/checksum and approval state |
| Vector DB | Replication or snapshot/reindex | Index/source version and access controls |
| Feature store | Replicated definitions/data snapshots | Freshness and point-in-time consistency |
| Agent runtime | Rebuild workers + durable checkpoints | Resume semantics and ownership |
| MCP/tool gateway | Regional service + least-privilege identity | Endpoint, authorization and audit |
| Training | Checkpoint/restart | Dataset and checkpoint integrity |
| Tracing/evaluation | Warm or restore | Audit retention and trace continuity |

## Agent side-effect safety

Never blindly replay an agent workflow after failover. Classify tool calls:

- Read-only and repeatable.
- Idempotent writes using an external idempotency key.
- Non-idempotent external side effects (payments, transfers, account changes).
- Human-approval-gated actions.

Persist workflow ID, step ID, tool invocation ID, request digest, approval state, external reference and final outcome. On recovery, query the external system for unknown outcomes before retrying. Enforce tool authorization and egress policy independently in DR.

## GPU capacity

Reserve/validate regional GPU quota and capacity before relying on it for RTO. Record GPU type, driver, CUDA, serving runtime, model memory footprint, tensor parallel configuration, model load time, KV cache capacity and sustainable tokens/sec. An H100 quota in the primary Region does not imply an H100 fleet exists in the DR Region.

## Safe degradation

- Fraud: use approved deterministic rules or hold high-risk transactions.
- Customer support: route only to approved model/provider with equivalent privacy controls.
- Recommendations: disable or use cached results.
- RAG: use a verified snapshot or disable sensitive retrieval.
- Non-critical agents: pause and resume from verified checkpoints.
- Training: stop and resume from a checkpoint.
