locals {
  org_url                 = "https://dev.azure.com/${var.ado_org_name}"
  main_ref                = "refs/heads/main"
  service_connection_name = "sc-fabric-lab-cicd"
  hosted_pool_name        = "Azure Pipelines"
  pool_name               = coalesce(var.self_hosted_pool_name, local.hosted_pool_name)
  cicd_client_id          = data.terraform_remote_state.bootstrap.outputs.cicd_sp_client_id
  cicd_object_id          = data.terraform_remote_state.bootstrap.outputs.cicd_sp_object_id
  stage_sps               = data.terraform_remote_state.bootstrap.outputs.stage_sps
  workspace_ids           = data.terraform_remote_state.fabric.outputs.workspace_ids
  deploy_stages           = toset(["test", "prod"])
  owner                   = one(data.azuredevops_users.owner.users)
}

data "azuredevops_users" "owner" {
  principal_name = var.owner_upn
}
