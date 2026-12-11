output "roles" {
  description = "Role name to restriction, users, members, row predicate and permitted columns per table."
  value       = local.roles
}

output "data_access_roles_json" {
  description = "Body for PUT /workspaces/{id}/items/{id}/dataAccessRoles."
  value       = jsonencode(local.data_access_roles)
}

output "conflicting_users" {
  description = "Users in several roles with different column sets; OneLake rejects RLS+CLS across roles for them."
  value       = local.conflicting_users
}

output "oversized_rules" {
  description = "Row rules above the 1000 character OneLake limit."
  value       = local.oversized_rules
}
