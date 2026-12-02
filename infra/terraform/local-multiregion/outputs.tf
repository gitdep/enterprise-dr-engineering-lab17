output "clusters" {
  description = "Local cluster connection details. Kubeconfig files and Terraform state contain credentials; keep them private."
  value = {
    for region, cluster in kind_cluster.region : region => {
      name            = cluster.name
      endpoint        = cluster.endpoint
      kubeconfig_path = cluster.kubeconfig_path
      host_http_port  = var.regions[region].host_http_port
      node_port       = 30080
    }
  }
}

output "kubectl_commands" {
  description = "Explicit kubectl commands for each regional cluster."
  value = {
    for region, cluster in kind_cluster.region : region => "kubectl --kubeconfig '${cluster.kubeconfig_path}' get nodes"
  }
}
