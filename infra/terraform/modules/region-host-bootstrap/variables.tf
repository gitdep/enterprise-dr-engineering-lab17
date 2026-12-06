variable "project_id" {
  description = "Stable DR Production 2.0 project identifier."
  type        = string

  validation {
    condition     = trimspace(var.project_id) != ""
    error_message = "project_id must be non-empty."
  }
}

variable "environment" {
  description = "Target environment label for the host bootstrap inventory."
  type        = string
  default     = "nonprod"

  validation {
    condition     = contains(["nonprod", "production"], var.environment)
    error_message = "environment must be nonprod or production."
  }
}

variable "hosts" {
  description = "Inventory for two preselected, separately managed Linux hosts. This module renders bootstrap artifacts; it does not create VMs or networks."
  type = map(object({
    role                        = string
    site_id                     = string
    host_id                     = string
    asset_id                    = string
    failure_domain_evidence_ref = string
    hostname                    = string
    management_endpoint         = string
    ssh_user                    = string
    os = object({
      distribution = string
      release      = string
      architecture = string
    })
    network = object({
      management_cidr = string
      region_cidr     = string
    })
  }))

  validation {
    condition = (
      length(keys(var.hosts)) == 2 &&
      contains(keys(var.hosts), "region-a") &&
      contains(keys(var.hosts), "region-b")
    )
    error_message = "hosts must contain exactly region-a and region-b."
  }

  validation {
    condition = (
      try(var.hosts["region-a"].role == "primary", false) &&
      try(var.hosts["region-b"].role == "warm-standby", false)
    )
    error_message = "Region A must be primary and Region B must be warm-standby in the baseline inventory."
  }

  validation {
    condition = (
      length(distinct([for host in values(var.hosts) : host.host_id])) == 2 &&
      length(distinct([for host in values(var.hosts) : host.asset_id])) == 2 &&
      length(distinct([for host in values(var.hosts) : host.hostname])) == 2 &&
      length(distinct([for host in values(var.hosts) : host.management_endpoint])) == 2 &&
      length(distinct([for host in values(var.hosts) : host.site_id])) == 2
    )
    error_message = "Region A and B must have distinct host, asset, hostname, management endpoint and site identifiers."
  }

  validation {
    condition = (
      length(distinct([for host in values(var.hosts) : host.failure_domain_evidence_ref])) == 2 &&
      alltrue([for host in values(var.hosts) : trimspace(host.failure_domain_evidence_ref) != ""])
    )
    error_message = "Each region needs a distinct, non-empty failure_domain_evidence_ref. This records evidence provenance; it does not independently prove physical isolation."
  }

  validation {
    condition = alltrue([
      for host in values(var.hosts) :
      contains(["ubuntu"], lower(host.os.distribution)) &&
      contains(["22.04", "24.04"], host.os.release) &&
      contains(["amd64", "arm64"], host.os.architecture) &&
      trimspace(host.hostname) != "" &&
      trimspace(host.management_endpoint) != "" &&
      trimspace(host.ssh_user) != "" &&
      host.ssh_user != "root"
    ])
    error_message = "Hosts must use Ubuntu 22.04/24.04 on amd64/arm64, a non-root SSH user, hostname and management endpoint."
  }

  validation {
    condition = alltrue([
      for host in values(var.hosts) :
      can(cidrhost(host.network.management_cidr, 0)) &&
      can(cidrhost(host.network.region_cidr, 0)) &&
      host.network.management_cidr != host.network.region_cidr
    ])
    error_message = "Each host must declare syntactically valid, distinct management and region CIDRs. Cross-region overlap and routing checks are deferred to Phase 11.4."
  }
}

variable "bootstrap" {
  description = "First-boot bootstrap identity. Supply a public SSH key only; never pass a private key or password to Terraform."
  type = object({
    admin_user         = string
    ssh_authorized_key = string
  })

  validation {
    condition = (
      can(regex("^[a-z_][a-z0-9_-]{0,31}$", var.bootstrap.admin_user)) &&
      var.bootstrap.admin_user != "root" &&
      can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521) [A-Za-z0-9+/=]+", var.bootstrap.ssh_authorized_key))
    )
    error_message = "bootstrap.admin_user must be a non-root Linux username and ssh_authorized_key must be an OpenSSH public key."
  }
}
