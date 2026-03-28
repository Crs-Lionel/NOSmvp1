terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.0"
    }
  }
}

provider "azurerm" {
  features {}
}

resource "azurerm_resource_group" "nos" {
  name     = var.resource_group
  location = var.location
  tags     = { Product = "narrative-os", ManagedBy = "terraform" }
}

resource "azurerm_kubernetes_cluster" "nos" {
  name                = var.cluster_name
  location            = azurerm_resource_group.nos.location
  resource_group_name = azurerm_resource_group.nos.name
  dns_prefix          = var.cluster_name
  kubernetes_version  = var.k8s_version

  default_node_pool {
    name       = "system"
    node_count = var.node_count
    vm_size    = var.vm_size
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin    = "azure"
    load_balancer_sku = "standard"
  }

  tags = { Product = "narrative-os", ManagedBy = "terraform" }
}
