locals {
  node_port_a = var.node_port_a
  node_port_b = var.node_port_b
}

# One schedulable kind control-plane node keeps this profile small enough for
# resource-constrained laptops. Region A/B are namespace and application
# boundaries here, not independent Kubernetes control planes.
resource "kind_cluster" "local" {
  name            = var.cluster_name
  node_image      = var.node_image
  kubeconfig_path = abspath("${path.module}/kubeconfig-local")
  wait_for_ready  = true

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    networking {
      api_server_address = "127.0.0.1"
    }

    node {
      role = "control-plane"

      extra_port_mappings {
        container_port = local.node_port_a
        host_port      = var.region_a_host_port
        listen_address = "127.0.0.1"
        protocol       = "TCP"
      }

      extra_port_mappings {
        container_port = local.node_port_b
        host_port      = var.region_b_host_port
        listen_address = "127.0.0.1"
        protocol       = "TCP"
      }
    }
  }
}
