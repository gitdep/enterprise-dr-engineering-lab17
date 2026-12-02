# 06 – Cyber Recovery and Clean-Room Restore

## Threat model

Regional DR protects against infrastructure/site loss. It does not protect against corrupted data or malicious changes that are replicated to the standby. Ransomware, destructive privileged access, supply-chain compromise, malicious schema/data changes and compromised automation can impact both production and DR.

## Required controls

- Separate backup account/project and administrative identity.
- Immutable/WORM retention and deletion protection.
- Offline or logically isolated copies where appropriate.
- Independent KMS/HSM recovery and dual-control processes.
- Point-in-time recovery logs with monitored retention gaps.
- Signed/versioned infrastructure and application artifacts.
- Known-good container images, model artifacts and configuration.
- Forensic logging and chain-of-custody evidence.
- Clean-room network and identity boundary.
- Malware, vulnerability, persistence and policy validation before reconnecting.

## Clean-room sequence

1. Declare cyber incident and isolate affected environments.
2. Preserve evidence and maintain legal/security chain of custody.
3. Identify earliest known compromise/corruption point.
4. Select a recovery point earlier than the compromise, with Risk/Business acceptance.
5. Provision isolated recovery infrastructure from trusted IaC/artifacts.
6. Recover keys and secrets under dual control.
7. Restore immutable backup and replay logs only to the approved recovery point.
8. Scan images, hosts, data and configuration.
9. Validate IAM, privilege, network egress, DNS and monitoring.
10. Validate financial and business invariants.
11. Approve staged reconnection and customer service restoration.
12. Rotate credentials and close persistence paths.

## Do not

- Assume the latest replica is clean.
- Reconnect the recovered environment before security clearance.
- Reuse potentially compromised credentials.
- Allow backup deletion rights to be inherited from ordinary production administration.
- Replay every event without checking for prior side effects.
