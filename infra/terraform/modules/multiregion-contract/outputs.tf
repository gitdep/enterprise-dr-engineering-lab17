output "normalized_topology" {
  description = "Validated provider-neutral topology contract. Contains identifiers and configuration metadata, not credentials."
  value       = local.normalized_topology
}

output "summary" {
  description = "High-level topology and failure-domain summary for validation and downstream provider modules."
  value = {
    project_id                = var.topology.project.id
    environment               = var.topology.project.environment
    profile                   = var.topology.project.profile
    region_ids                = sort(keys(var.topology.regions))
    write_authority_region    = local.write_authority_region
    shared_host_group         = length(distinct([for region in values(var.topology.regions) : region.failure_domain.host_group])) == 1
    shared_kubernetes_cluster = length(distinct([for region in values(var.topology.regions) : region.kubernetes.cluster_ref])) == 1
    state_mode                = var.topology.state_policy.mode
    remote_state_hardening    = var.topology.state_policy.mode == "remote" && var.topology.state_policy.encryption_required && var.topology.state_policy.locking_required
  }
}
