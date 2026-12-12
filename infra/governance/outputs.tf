output "stage" {
  description = "Stage of the selected Terraform workspace."
  value       = local.stage
}

output "restriction_group_ids" {
  value = local.restriction_group_ids
}

output "restriction_members" {
  value = { for restriction, users in local.users_by_restriction : restriction => sort(distinct([for user in users : user if contains(keys(local.user_object_ids), user)])) }
}

output "unmapped_users" {
  description = "User-IDs in TR_AUTH_PERMISSIONS without a row in user_directory.csv."
  value       = local.unmapped_users
}

output "missing_in_entra" {
  description = "User-IDs mapped in user_directory.csv but not found in Entra."
  value       = local.missing_in_entra
}

output "onelake_role_names" {
  value = sort(keys(module.onelake_roles.roles))
}

output "data_access_roles_json" {
  description = "Body for apply_roles.py (PUT dataAccessRoles)."
  value       = module.onelake_roles.data_access_roles_json
}

output "onelake_conflicting_users" {
  value = module.onelake_roles.conflicting_users
}

output "fact_view_matrix" {
  description = "Usergroup to fact views. View GRANT/DENY stays in workspace/warehouse/gen_grants.py."
  value       = { for usergroup, views in local.fact_view_map : usergroup => sort(views) }
}

output "fact_view_workspace_viewers" {
  value = sort(local.fact_view_usergroups)
}
