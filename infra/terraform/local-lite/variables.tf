variable "cluster_name" {
  description = "Single local kind cluster used to emulate two regional application namespaces."
  type        = string
  default     = "dr-local"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.cluster_name))
    error_message = "cluster_name must be a lowercase DNS label."
  }
}

variable "node_image" {
  description = "Digest-pinned kind node image; update only after validating kind/Kubernetes compatibility."
  type        = string
  default     = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"
}

variable "region_a_host_port" {
  description = "Mac loopback port mapped to the Region A NodePort service."
  type        = number
  default     = 18080

  validation {
    condition     = var.region_a_host_port >= 1024 && var.region_a_host_port <= 65535 && var.region_a_host_port == floor(var.region_a_host_port)
    error_message = "region_a_host_port must be an integer TCP port between 1024 and 65535."
  }
}

variable "region_b_host_port" {
  description = "Mac loopback port mapped to the Region B NodePort service."
  type        = number
  default     = 28080

  validation {
    condition     = var.region_b_host_port >= 1024 && var.region_b_host_port <= 65535 && var.region_b_host_port == floor(var.region_b_host_port)
    error_message = "region_b_host_port must be an integer TCP port between 1024 and 65535."
  }
}

variable "node_port_a" {
  description = "Kubernetes NodePort for Region A app."
  type        = number
  default     = 30080

  validation {
    condition     = var.node_port_a >= 30000 && var.node_port_a <= 32767 && var.node_port_a == floor(var.node_port_a)
    error_message = "node_port_a must be an integer Kubernetes NodePort between 30000 and 32767."
  }
}

variable "node_port_b" {
  description = "Kubernetes NodePort for Region B app."
  type        = number
  default     = 30081

  validation {
    condition     = var.node_port_b >= 30000 && var.node_port_b <= 32767 && var.node_port_b == floor(var.node_port_b) && var.node_port_b != var.node_port_a
    error_message = "node_port_b must be an integer Kubernetes NodePort between 30000 and 32767 and differ from node_port_a."
  }
}

