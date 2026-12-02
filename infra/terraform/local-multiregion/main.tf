locals {
  node_port = 30080
}

resource "kind_cluster" "region" {
  for_each = var.regions

  name            = "${var.cluster_name_prefix}-${each.key}"
  node_image      = var.node_image
  kubeconfig_path = abspath("${path.module}/kubeconfig-${each.key}")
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
        container_port = local.node_port
        host_port      = each.value.host_http_port
        listen_address = "127.0.0.1"
        protocol       = "TCP"
      }
    }

    node {
      role = "worker"
    }
  }
}
