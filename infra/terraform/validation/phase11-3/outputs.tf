output "provisioning_summary" {
  description = "Summary of provider-neutral host bootstrap artifact validation."
  value       = module.region_hosts.provisioning_summary
}

output "region_bootstrap_metadata" {
  description = "Rendered cloud-init documents for validation only. These contain a placeholder public key in this validation root."
  value = {
    for region_id, host in module.region_hosts.host_bootstrap_artifacts : region_id => {
      hostname            = host.hostname
      host_id             = host.host_id
      site_id             = host.site_id
      architecture        = host.architecture
      cloud_config_base64 = host.cloud_config_base64
    }
  }
}
