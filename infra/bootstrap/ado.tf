variable "devops_state_path" {
  type    = string
  default = "../devops/terraform.tfstate"
}

locals {
  devops_state_file = "${path.module}/${var.devops_state_path}"
}

data "terraform_remote_state" "devops" {
  count = fileexists(local.devops_state_file) ? 1 : 0

  backend = "local"

  config = {
    path = local.devops_state_file
  }

  defaults = {
    ado_service_connection_wif        = null
    ado_stage_service_connection_wifs = {}
  }
}

locals {
  ado_wif = try(data.terraform_remote_state.devops[0].outputs.ado_service_connection_wif, null)
  ado_wif_ready = (
    local.ado_wif != null
    && try(local.ado_wif.issuer, "") != ""
    && try(local.ado_wif.subject, "") != ""
  )
  ado_stage_wif = {
    for stage, wif in try(data.terraform_remote_state.devops[0].outputs.ado_stage_service_connection_wifs, {}) : stage => wif
    if contains(local.deploy_stages, stage) && try(wif.issuer, "") != "" && try(wif.subject, "") != ""
  }
}

resource "azuread_application_federated_identity_credential" "ado" {
  count = local.ado_wif_ready ? 1 : 0

  application_id = azuread_application.cicd.id
  display_name   = "ado-sc-fabric-lab-cicd"
  description    = "Azure DevOps service connection sc-fabric-lab-cicd (infra/devops)"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = local.ado_wif.issuer
  subject        = local.ado_wif.subject
}

output "ado_federated_credential" {
  value = local.ado_wif_ready ? local.ado_wif : null
}
