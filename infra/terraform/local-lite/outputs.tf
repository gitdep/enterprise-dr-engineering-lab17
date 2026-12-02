output "cluster" {
  description = "Single local cluster and logical regional endpoint mappings."
  value = {
    name            = kind_cluster.local.name
    endpoint        = kind_cluster.local.endpoint
    kubeconfig_path = kind_cluster.local.kubeconfig_path
    region_a        = "http://127.0.0.1:${var.region_a_host_port}"
    region_b        = "http://127.0.0.1:${var.region_b_host_port}"
    node_port_a     = var.node_port_a
    node_port_b     = var.node_port_b
  }
}
