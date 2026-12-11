terraform {
  required_version = ">= 1.9"

  required_providers {
    azuredevops = {
      source  = "microsoft/azuredevops"
      version = "~> 1.16"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.16"
    }
  }
}

provider "azuredevops" {
  org_service_url = local.org_url
  tenant_id       = var.tenant_id
  use_cli         = true
  use_msi         = false
}

provider "fabric" {
  tenant_id = var.tenant_id
  use_cli   = true
  preview   = true
}

data "terraform_remote_state" "bootstrap" {
  backend = "local"

  config = {
    path = "${path.module}/../bootstrap/terraform.tfstate"
  }
}

data "terraform_remote_state" "fabric" {
  backend = "local"

  config = {
    path = "${path.module}/../fabric/terraform.tfstate"
  }
}
