output "kube_config"    { value = azurerm_kubernetes_cluster.nos.kube_config_raw; sensitive = true }
output "cluster_fqdn"  { value = azurerm_kubernetes_cluster.nos.fqdn }
output "cluster_name"  { value = azurerm_kubernetes_cluster.nos.name }
