resource "azuredevops_environment" "stage" {
  for_each = local.deploy_stages

  project_id = azuredevops_project.lab.id
  name       = each.key
}

resource "azuredevops_check_approval" "prod" {
  project_id            = azuredevops_project.lab.id
  target_resource_id    = azuredevops_environment.stage["prod"].id
  target_resource_type  = "environment"
  requester_can_approve = true
  instructions          = "Check the test stage result before deploy to ws-fabriclab-prod."
  timeout               = 1440
  approvers             = [local.owner.id]
}

resource "azuredevops_variable_group" "stage" {
  for_each = local.deploy_stages

  project_id   = azuredevops_project.lab.id
  name         = "fabric-lab-${each.key}"
  description  = "Fabric deploy settings for ${each.key}"
  allow_access = false

  variable {
    name  = "FABRIC_ENVIRONMENT"
    value = each.key
  }

  variable {
    name  = "FABRIC_WS_ID"
    value = local.workspace_ids[each.key]
  }
}
