variable "cluster_name_prefix" {
  description = "Prefix used for the two local kind cluster names. Changing it replaces both clusters."
  type        = string
  default     = "dr"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.cluster_name_prefix))
    error_message = "cluster_name_prefix must be a lowercase DNS label."
  }
}

variable "node_image" {
  description = "Digest-pinned kind node image. Update only after validating the kind release and Kubernetes patch matrix."
  type        = string
  default     = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"
}

variable "regions" {
  description = "Local region names and stable host ports used to reach each cluster's NodePort service."
  type = map(object({
    host_http_port = number
  }))
  default = {
    "region-a" = { host_http_port = 18080 }
    "region-b" = { host_http_port = 28080 }
  }

  validation {
    condition = alltrue([
      for region in values(var.regions) :
      region.host_http_port >= 1024 && region.host_http_port <= 65535 && region.host_http_port == floor(region.host_http_port)
    ])
    error_message = "host_http_port values must be integer TCP ports between 1024 and 65535."
  }

  validation {
    condition     = length(distinct([for region in values(var.regions) : region.host_http_port])) == length(var.regions)
    error_message = "Each region must use a unique host_http_port."
  }

  validation {
    condition     = length(var.regions) == 2 && contains(keys(var.regions), "region-a") && contains(keys(var.regions), "region-b")
    error_message = "This lab expects exactly region-a and region-b."
  }
}
