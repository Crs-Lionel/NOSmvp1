terraform {
  required_providers {
    null = { source = "hashicorp/null"; version = "~> 3.0" }
  }
}

resource "null_resource" "k3s_install" {
  for_each = toset(var.server_ips)

  connection {
    type        = "ssh"
    host        = each.value
    user        = var.ssh_user
    private_key = file(var.ssh_key_path)
  }

  provisioner "remote-exec" {
    inline = [
      "curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=${var.k3s_version} sh -",
      "sudo systemctl enable k3s",
      "sudo systemctl start k3s",
      "sudo k3s kubectl wait --for=condition=Ready node --all --timeout=120s",
    ]
  }

  provisioner "local-exec" {
    command = "scp -i ${var.ssh_key_path} -o StrictHostKeyChecking=no ${var.ssh_user}@${each.value}:/etc/rancher/k3s/k3s.yaml ./kubeconfig-${each.value}.yaml && sed -i 's/127.0.0.1/${each.value}/g' ./kubeconfig-${each.value}.yaml"
  }
}
