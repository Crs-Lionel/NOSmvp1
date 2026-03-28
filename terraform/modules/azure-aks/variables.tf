variable "cluster_name"    { type = string }
variable "location"        { type = string; default = "eastus" }
variable "resource_group"  { type = string }
variable "node_count"      { type = number; default = 3 }
variable "vm_size"         { type = string; default = "Standard_D4s_v3" }
variable "k8s_version"     { type = string; default = "1.29" }
