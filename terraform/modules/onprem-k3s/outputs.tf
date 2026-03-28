output "kubeconfig_paths" {
  description = "Local paths to generated kubeconfig files"
  value       = [for ip in var.server_ips : "./kubeconfig-${ip}.yaml"]
}
