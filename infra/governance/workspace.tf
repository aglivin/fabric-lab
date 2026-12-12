locals {
  fact_view_usergroups = toset([
    for usergroup in keys(local.fact_view_map) : usergroup if !contains(var.usergroups_with_workspace_role[local.stage], usergroup)
  ])
}

resource "fabric_workspace_role_assignment" "fact_view" {
  for_each = local.fact_view_usergroups

  workspace_id = local.workspace_id
  role         = "Viewer"

  principal = {
    id   = data.azuread_group.usergroup[each.value].object_id
    type = "Group"
  }
}
