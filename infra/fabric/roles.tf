locals {
  bootstrap = data.terraform_remote_state.bootstrap.outputs

  cicd_admin_assignments = {
    for key in setsubtract(keys(local.workspace_names), keys(local.bootstrap.stage_sps)) : "${key}/cicd-sp" => {
      workspace_key  = key
      principal_id   = local.bootstrap.cicd_sp_object_id
      principal_type = "ServicePrincipal"
      role           = "Admin"
    }
  }

  stage_admin_assignments = {
    for stage, sp in local.bootstrap.stage_sps : "${stage}/cicd-${stage}-sp" => {
      workspace_key  = stage
      principal_id   = sp.object_id
      principal_type = "ServicePrincipal"
      role           = "Admin"
    }
  }

  controlling_viewer_assignments = {
    for stage in local.stages : "${stage}/g-controlling-all" => {
      workspace_key  = stage
      principal_id   = local.bootstrap.group_object_ids["g-controlling-all"]
      principal_type = "Group"
      role           = "Viewer"
    }
  }

  steward_assignments = {
    "dev/g-dq-stewards" = {
      workspace_key  = "dev"
      principal_id   = local.bootstrap.group_object_ids["g-dq-stewards"]
      principal_type = "Group"
      role           = "Contributor"
    }
  }

  role_assignments = merge(
    local.cicd_admin_assignments,
    local.stage_admin_assignments,
    local.controlling_viewer_assignments,
    local.steward_assignments,
  )
}

resource "fabric_workspace_role_assignment" "lab" {
  for_each = local.role_assignments

  workspace_id = fabric_workspace.lab[each.value.workspace_key].id
  role         = each.value.role

  principal = {
    id   = each.value.principal_id
    type = each.value.principal_type
  }
}
