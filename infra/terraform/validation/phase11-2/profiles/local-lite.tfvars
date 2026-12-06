topology = {
  project = {
    id          = "dr-production-2"
    environment = "local"
    profile     = "local-lite"
    owner       = "platform-infrastructure"
  }

  # Policy metadata for this local validation profile. The validator root uses
  # Terraform's default local backend and does not provision infrastructure.
  state_policy = {
    mode                = "local"
    encryption_required = false
    locking_required    = false
  }

  regions = {
    "region-a" = {
      role     = "primary"
      provider = "kind"
      location = "local"

      failure_domain = {
        scope         = "namespace"
        host_group    = "local-docker-host"
        cluster_group = "dr-local"
      }

      network = {
        cidr                 = ""
        private_connectivity = false
      }

      kubernetes = {
        enabled           = true
        cluster_ref       = "dr-local"
        namespace         = "region-a"
        lifecycle_owner   = "terraform"
        application_owner = "argocd"
      }

      traffic = {
        production_traffic = true
        write_authority    = true
      }
    }

    "region-b" = {
      role     = "warm-standby"
      provider = "kind"
      location = "local"

      failure_domain = {
        scope         = "namespace"
        host_group    = "local-docker-host"
        cluster_group = "dr-local"
      }

      network = {
        cidr                 = ""
        private_connectivity = false
      }

      kubernetes = {
        enabled           = true
        cluster_ref       = "dr-local"
        namespace         = "region-b"
        lifecycle_owner   = "terraform"
        application_owner = "argocd"
      }

      traffic = {
        production_traffic = false
        write_authority    = false
      }
    }
  }
}
