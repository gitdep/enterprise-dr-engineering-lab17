output "host_bootstrap_artifacts" {
  description = "Per-region first-boot cloud-init documents and non-secret host inventory metadata. No VM, network or Kubernetes resource is created by this module."
  value = {
    for region_id, host in var.hosts : region_id => {
      role                        = host.role
      site_id                     = host.site_id
      host_id                     = host.host_id
      asset_id                    = host.asset_id
      failure_domain_evidence_ref = host.failure_domain_evidence_ref
      hostname                    = host.hostname
      management_endpoint         = host.management_endpoint
      ssh_user                    = host.ssh_user
      distribution                = host.os.distribution
      release                     = host.os.release
      architecture                = host.os.architecture
      cloud_config                = local.rendered_cloud_config[region_id]
      cloud_config_base64         = base64encode(local.rendered_cloud_config[region_id])
    }
  }
}

output "provisioning_summary" {
  description = "Explicit scope marker for the provider-neutral bootstrap-artifact stage."
  value = {
    project_id                           = var.project_id
    environment                          = var.environment
    regions                              = sort(keys(var.hosts))
    independent_host_ids_declared        = length(distinct([for host in values(var.hosts) : host.host_id])) == 2
    independent_sites_declared           = length(distinct([for host in values(var.hosts) : host.site_id])) == 2
    independent_failure_domains_declared = length(distinct([for host in values(var.hosts) : host.failure_domain_evidence_ref])) == 2
    provisioning_stage                   = "BOOTSTRAP_ARTIFACTS_ONLY"
    provider_resources_created           = false
    physical_independence_verified       = false
    kubernetes_installed                 = false
    network_isolation_verified           = false
  }
}
