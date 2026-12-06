locals {
  normalized_topology = {
    api_version  = "dr.infrastructure/v1alpha1"
    project      = var.topology.project
    state_policy = var.topology.state_policy
    regions = {
      for region_id, region in var.topology.regions : region_id => merge(region, {
        id = region_id
      })
    }
  }

  write_authority_region = try(one([
    for region_id, region in var.topology.regions : region_id
    if region.traffic.write_authority
  ]), "INVALID_CONTRACT")
}
