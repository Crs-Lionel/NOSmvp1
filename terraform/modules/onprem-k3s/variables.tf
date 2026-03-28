variable "server_ips"    { type = list(string); description = "IP addresses of k3s server nodes" }
variable "ssh_user"      { type = string; default = "ubuntu" }
variable "ssh_key_path"  { type = string; description = "Path to SSH private key" }
variable "k3s_version"   { type = string; default = "v1.29.2+k3s1" }
