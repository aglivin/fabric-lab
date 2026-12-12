locals {
  stages = toset(var.stages)
  workspace_names = merge(
    { for stage in local.stages : stage => "${var.workspace_prefix}-${stage}" },
    { ado = "${var.workspace_prefix}-ado" },
  )
}

resource "fabric_workspace" "lab" {
  for_each = local.workspace_names

  display_name = each.value
  capacity_id  = data.fabric_capacity.trial.id

  identity = {
    type = "SystemAssigned"
  }

  lifecycle {
    prevent_destroy = true
  }
}
