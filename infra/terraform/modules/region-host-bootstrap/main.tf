locals {
  common_packages = [
    "ca-certificates",
    "chrony",
    "curl",
    "jq",
    "rsync",
  ]

  cloud_config = {
    for region_id, host in var.hosts : region_id => {
      hostname          = host.hostname
      preserve_hostname = false
      manage_etc_hosts  = true
      disable_root      = true
      ssh_pwauth        = false
      package_update    = true
      package_upgrade   = false
      packages          = local.common_packages

      users = [
        {
          name                = var.bootstrap.admin_user
          gecos               = "DR Production 2.0 bootstrap operator"
          groups              = ["adm", "sudo"]
          shell               = "/bin/bash"
          lock_passwd         = true
          sudo                = ["ALL=(ALL) NOPASSWD:ALL"]
          ssh_authorized_keys = [var.bootstrap.ssh_authorized_key]
        }
      ]

      write_files = [
        {
          path        = "/etc/dr-production/region.env"
          owner       = "root:root"
          permissions = "0644"
          content = join("\n", [
            "PROJECT_ID=${var.project_id}",
            "ENVIRONMENT=${var.environment}",
            "REGION_ID=${region_id}",
            "REGION_ROLE=${host.role}",
            "SITE_ID=${host.site_id}",
            "HOST_ID=${host.host_id}",
            "ASSET_ID=${host.asset_id}",
            "FAILURE_DOMAIN_EVIDENCE_REF=${host.failure_domain_evidence_ref}",
            "HOST_ARCHITECTURE=${host.os.architecture}",
            "",
          ])
        }
      ]

      runcmd = [
        ["systemctl", "enable", "--now", "chrony"],
        ["timedatectl", "set-ntp", "true"],
      ]
    }
  }

  rendered_cloud_config = {
    for region_id, config in local.cloud_config :
    region_id => "#cloud-config\n${yamlencode(config)}"
  }
}
