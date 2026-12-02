# ADR-0001: Local control plane is simulation-only

- Status: Accepted
- Context: The lab needs a deterministic way to demonstrate writer ownership, freeze and epoch transitions without requiring a cloud account or distributed coordinator.
- Decision: Use a single local `control.json` as the simulator's authority record.
- Consequences: The lab is easy to run and test, but the file is not quorum-backed, independently fenced or fault tolerant. It must never be reused as a production control plane. Production needs an independently available quorum/lease/consensus and data-plane-enforced fencing.
