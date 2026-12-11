terraform {
  required_version = ">= 1.9"

  required_providers {
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.16"
    }
  }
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
