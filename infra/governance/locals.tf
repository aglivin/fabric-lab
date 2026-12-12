locals {
  stage_by_terraform_workspace = { default = "dev", test = "test", prod = "prod" }
  stage                        = local.stage_by_terraform_workspace[terraform.workspace]
  owns_restriction_groups      = local.stage == "dev"

  data_dir         = coalesce(var.data_dir, "${path.module}/../../data")
  permissions      = csvdecode(file("${local.data_dir}/TR_AUTH_PERMISSIONS.csv"))
  user_usergroups  = csvdecode(file("${local.data_dir}/TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv"))
  fact_views       = csvdecode(file("${local.data_dir}/TR_AUTH_PERMISSIONS_FACT_VIEW.csv"))
  directory        = csvdecode(file("${local.data_dir}/user_directory.csv"))
  dimension_values = jsondecode(file(coalesce(var.dimension_values_path, "${path.module}/dimension_values.json")))

  upn_by_user  = { for row in local.directory : row.user_id => lower(row.upn) }
  restrictions = toset([for row in local.permissions : row["Restriction"]])
  usergroups   = toset(concat([for row in local.user_usergroups : row["Usergroup"]], [for row in local.fact_views : row["Usergroup"]]))

  users_by_restriction = {
    for row in local.permissions : row["Restriction"] => row["User-ID"]...
  }

  unmapped_users = sort(distinct([
    for row in local.permissions : row["User-ID"] if !contains(keys(local.upn_by_user), row["User-ID"])
  ]))

  fabric        = data.terraform_remote_state.fabric.outputs
  workspace_id  = local.fabric.workspace_ids[local.stage]
  lakehouse_id  = local.fabric.lakehouse_ids["${local.stage}/${var.lakehouse_name}"]
  fact_view_map = { for row in local.fact_views : row["Usergroup"] => row["FactView"]... }
}
