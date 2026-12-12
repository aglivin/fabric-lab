output "group_object_ids" {
  value = { for name, group in azuread_group.lab : name => group.object_id }
}

output "tf_user_app_client_id" {
  value = azuread_application.tf_user.client_id
}

output "cicd_sp_client_id" {
  value = azuread_application.cicd.client_id
}

output "cicd_sp_object_id" {
  value = azuread_service_principal.cicd.object_id
}

output "stage_sps" {
  value = {
    for stage in local.deploy_stages : stage => {
      client_id = azuread_application.stage[stage].client_id
      object_id = azuread_service_principal.stage[stage].object_id
    }
  }
}

output "fabric_api_sp_group_id" {
  value = azuread_group.fabric_api_principals.object_id
}

output "user_object_ids" {
  value = { for upn, user in azuread_user.lab : upn => user.object_id }
}

output "user_passwords" {
  value     = { for upn, password in random_password.user : upn => password.result }
  sensitive = true
}
