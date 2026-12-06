# EXAMPLE ONLY. These TEST-NET addresses and identifiers are documentation fixtures,
# not real endpoints or proof of independent infrastructure.
hosts = {
  "region-a" = {
    role                        = "primary"
    site_id                     = "site-a-example"
    host_id                     = "host-a-example"
    asset_id                    = "asset-a-example"
    failure_domain_evidence_ref = "EXAMPLE-ONLY-VERIFY-REGION-A-HOST"
    hostname                    = "dr-region-a-01"
    management_endpoint         = "198.51.100.11"
    ssh_user                    = "ubuntu"
    os                          = { distribution = "ubuntu", release = "24.04", architecture = "arm64" }
    network                     = { management_cidr = "198.51.100.0/24", region_cidr = "10.50.0.0/16" }
  }
  "region-b" = {
    role                        = "warm-standby"
    site_id                     = "site-b-example"
    host_id                     = "host-b-example"
    asset_id                    = "asset-b-example"
    failure_domain_evidence_ref = "EXAMPLE-ONLY-VERIFY-REGION-B-HOST"
    hostname                    = "dr-region-b-01"
    management_endpoint         = "203.0.113.12"
    ssh_user                    = "ubuntu"
    os                          = { distribution = "ubuntu", release = "24.04", architecture = "arm64" }
    network                     = { management_cidr = "203.0.113.128/25", region_cidr = "10.60.0.0/16" }
  }
}
