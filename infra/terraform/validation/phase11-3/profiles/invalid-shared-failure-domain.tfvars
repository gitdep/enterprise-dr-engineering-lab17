# NEGATIVE TEST: both regions claim the same host/site/failure-domain evidence.
hosts = {
  "region-a" = {
    role                        = "primary"
    site_id                     = "same-site"
    host_id                     = "same-host"
    asset_id                    = "same-asset"
    failure_domain_evidence_ref = "SAME-EVIDENCE"
    hostname                    = "dr-region-a-01"
    management_endpoint         = "198.51.100.11"
    ssh_user                    = "ubuntu"
    os                          = { distribution = "ubuntu", release = "24.04", architecture = "arm64" }
    network                     = { management_cidr = "198.51.100.0/24", region_cidr = "10.50.0.0/16" }
  }
  "region-b" = {
    role                        = "warm-standby"
    site_id                     = "same-site"
    host_id                     = "same-host"
    asset_id                    = "same-asset"
    failure_domain_evidence_ref = "SAME-EVIDENCE"
    hostname                    = "dr-region-b-01"
    management_endpoint         = "203.0.113.12"
    ssh_user                    = "ubuntu"
    os                          = { distribution = "ubuntu", release = "24.04", architecture = "arm64" }
    network                     = { management_cidr = "203.0.113.128/25", region_cidr = "10.60.0.0/16" }
  }
}
