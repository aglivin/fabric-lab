terraform {
  required_version = ">= 1.9"

  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.16"
    }
  }
}

provider "azuread" {
  tenant_id = var.tenant_id
  use_cli   = true
}

provider "fabric" {
  tenant_id = var.tenant_id
  use_cli   = true
  preview   = true
}

data "terraform_remote_state" "fabric" {
  backend = "local"

  config = {
    path = "${path.module}/../fabric/terraform.tfstate"
  }
}
