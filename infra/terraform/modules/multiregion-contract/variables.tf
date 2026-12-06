variable "topology" {
  description = "Provider-neutral infrastructure contract for the DR Production 2.0 Region A/B topology. This module validates and normalizes inputs only; it creates no infrastructure."

  type = object({
    project = object({
      id          = string
      environment = string
      profile     = string
      owner       = string
    })
    state_policy = object({
      mode                = string
      encryption_required = bool
      locking_required    = bool
    })
    regions = map(object({
      role     = string
      provider = string
      location = string
      failure_domain = object({
        scope         = string
        host_group    = string
        cluster_group = string
      })
      network = object({
        cidr                 = string
        private_connectivity = bool
      })
      kubernetes = object({
        enabled           = bool
        cluster_ref       = string
        namespace         = string
        lifecycle_owner   = string
        application_owner = string
      })
      traffic = object({
        production_traffic = bool
        write_authority    = bool
      })
    }))
  })

  validation {
    condition = (
      trimspace(var.topology.project.id) != "" &&
      trimspace(var.topology.project.owner) != "" &&
      contains(["local", "nonprod", "production"], var.topology.project.environment) &&
      contains(["local-lite", "local-multicluster", "independent-host", "cloud-multiregion"], var.topology.project.profile)
    )
    error_message = "Project id/owner must be non-empty and environment/profile must use a supported value."
  }

  validation {
    condition = (
      length(keys(var.topology.regions)) == 2 &&
      contains(keys(var.topology.regions), "region-a") &&
      contains(keys(var.topology.regions), "region-b")
    )
    error_message = "The Phase 11.2 contract requires exactly region-a and region-b."
  }

  validation {
    condition = (
      length([for region in values(var.topology.regions) : region if region.traffic.write_authority]) == 1
    )
    error_message = "Exactly one region must hold write authority in the declared baseline topology."
  }

  validation {
    condition = (
      try(var.topology.regions["region-a"].role == "primary", false) &&
      try(var.topology.regions["region-b"].role == "warm-standby", false) &&
      try(var.topology.regions["region-a"].traffic.write_authority, false) &&
      try(!var.topology.regions["region-b"].traffic.write_authority, false) &&
      try(var.topology.regions["region-a"].traffic.production_traffic, false) &&
      try(!var.topology.regions["region-b"].traffic.production_traffic, false)
    )
    error_message = "Baseline roles must be Region A primary/traffic-enabled/writer and Region B warm-standby/traffic-disabled/non-writer."
  }

  validation {
    condition = alltrue([
      for region in values(var.topology.regions) :
      contains(["namespace", "cluster", "host", "availability-zone", "region"], region.failure_domain.scope) &&
      trimspace(region.failure_domain.host_group) != "" &&
      trimspace(region.failure_domain.cluster_group) != "" &&
      trimspace(region.provider) != "" &&
      trimspace(region.location) != ""
    ])
    error_message = "Each region must declare a supported failure-domain scope, host group, cluster group, provider and location."
  }

  validation {
    condition = alltrue([
      for region in values(var.topology.regions) :
      region.kubernetes.enabled &&
      trimspace(region.kubernetes.cluster_ref) != "" &&
      trimspace(region.kubernetes.namespace) != "" &&
      region.kubernetes.lifecycle_owner == "terraform" &&
      region.kubernetes.application_owner == "argocd"
      ]) && length(distinct([
        for region in values(var.topology.regions) : region.kubernetes.namespace
    ])) == 2
    error_message = "Each region must have a Kubernetes cluster reference and unique namespace; Terraform owns cluster lifecycle and Argo CD owns application resources."
  }

  validation {
    condition = (
      var.topology.project.profile == "local-lite" ? (
        alltrue([for region in values(var.topology.regions) : region.failure_domain.scope == "namespace"]) &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.host_group])) == 1 &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.cluster_group])) == 1 &&
        length(distinct([for region in values(var.topology.regions) : region.kubernetes.cluster_ref])) == 1
        ) : var.topology.project.profile == "local-multicluster" ? (
        alltrue([for region in values(var.topology.regions) : region.failure_domain.scope == "cluster"]) &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.host_group])) == 1 &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.cluster_group])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.kubernetes.cluster_ref])) == 2
        ) : var.topology.project.profile == "independent-host" ? (
        alltrue([for region in values(var.topology.regions) : contains(["host", "region"], region.failure_domain.scope)]) &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.host_group])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.cluster_group])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.kubernetes.cluster_ref])) == 2
        ) : (
        alltrue([for region in values(var.topology.regions) : region.failure_domain.scope == "region"]) &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.host_group])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.failure_domain.cluster_group])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.location])) == 2 &&
        length(distinct([for region in values(var.topology.regions) : region.kubernetes.cluster_ref])) == 2
      )
    )
    error_message = "Failure-domain declarations do not satisfy the selected profile (local-lite, local-multicluster, independent-host or cloud-multiregion)."
  }

  validation {
    condition = (
      !contains(["independent-host", "cloud-multiregion"], var.topology.project.profile) ||
      alltrue([for region in values(var.topology.regions) : region.network.private_connectivity && trimspace(region.network.cidr) != ""])
    )
    error_message = "Independent-host and cloud-multiregion profiles must declare a network CIDR and private connectivity for each region."
  }

  validation {
    condition = (
      !(var.topology.project.environment == "production" || var.topology.project.profile == "cloud-multiregion") ||
      (
        var.topology.state_policy.mode == "remote" &&
        var.topology.state_policy.encryption_required &&
        var.topology.state_policy.locking_required
      )
    )
    error_message = "Production and cloud-multiregion profiles require a remote, encrypted and locked Terraform state policy."
  }

  validation {
    condition     = contains(["local", "remote"], var.topology.state_policy.mode)
    error_message = "state_policy.mode must be local or remote."
  }
}
