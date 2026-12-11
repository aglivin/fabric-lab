terraform {
  required_version = ">= 1.9"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.0"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.16"
    }
  }
}

provider "azurerm" {
  features {}

  subscription_id     = var.subscription_id
  tenant_id           = var.tenant_id
  use_cli             = true
  storage_use_azuread = true
}

provider "azapi" {
  subscription_id = var.subscription_id
  tenant_id       = var.tenant_id
  use_cli         = true
}

provider "fabric" {
  tenant_id = var.tenant_id
  use_cli   = true
  preview   = true
}

data "azurerm_client_config" "current" {}

data "terraform_remote_state" "fabric" {
  backend = "local"

  config = {
    path = "${path.module}/../fabric/terraform.tfstate"
  }
}
