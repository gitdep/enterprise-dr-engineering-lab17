# 07 – DR Testing and Exercise Program

## Exercise levels

| Level | Exercise | Evidence |
|---|---|---|
| 1 | Backup restore sample | Restore log, checksum, recovered data validation |
| 2 | Component failover | DB/Redis/Kafka failover result |
| 3 | AZ outage | Surviving capacity and service SLO |
| 4 | Region failover | End-to-end actual RTO/RPO and MBCO |
| 5 | Cyber recovery | Clean-room restore and security sign-off |
| 6 | Failback | Reverse replication, writer handoff and return to standby topology |
| 7 | Full BCP | People, partners, manual workarounds and customer communications |

## Scenario catalogue

- Primary database failure.
- Inter-region network partition.
- Entire primary Region outage.
- Standby lag beyond RPO.
- Replica corruption.
- KMS/HSM unavailability.
- Identity provider outage.
- Container registry unavailable.
- Kafka cluster loss and replay.
- Payment provider timeout/unknown result.
- DNS/global traffic manager error.
- Compromised privileged credentials.
- Model registry or GPU capacity unavailable.
- Failed failback after writer transfer.

## Test controls

- Use a written hypothesis and bounded blast radius.
- Obtain change approval and business window.
- Define stop/abort conditions.
- Use synthetic or explicitly approved test transactions.
- Protect real customer funds and external counterparties.
- Collect timestamps from a consistent clock source.
- Record actual RTO/RPO, errors, manual steps and evidence.
- Create owned remediation items; retest failures.

## Exit criteria

A test is not a pass merely because the target API returns 200. Validate data correctness, business flow, security, capacity, dependencies, event processing and customer impact. A missed objective remains a failed test even if service eventually recovered.
