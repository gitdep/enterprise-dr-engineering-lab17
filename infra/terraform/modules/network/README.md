# Network module contract

Inputs to define: provider region, VPC/VNet CIDR, AZs, private/public/data subnet sizes, route tables, NAT/egress, private service endpoints, inter-region connectivity, firewall policy, DNS zones, DDoS/WAF attachments and flow-log destination.

Acceptance: no CIDR overlap; DR can reach required providers and KMS/HSM without Primary; production and cyber-recovery trust boundaries are separate; failover routing is tested from independent probes.
