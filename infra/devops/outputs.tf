output "project_id" {
  value = azuredevops_project.lab.id
}

output "repo_remote_url" {
  value = azuredevops_git_repository.lab.remote_url
}

output "service_connection_id" {
  value = azuredevops_serviceendpoint_azurerm.cicd.id
}

output "ado_service_connection_wif" {
  value = {
    issuer  = azuredevops_serviceendpoint_azurerm.cicd.workload_identity_federation_issuer
    subject = azuredevops_serviceendpoint_azurerm.cicd.workload_identity_federation_subject
  }
}

output "ado_stage_service_connection_wifs" {
  value = {
    for stage, endpoint in azuredevops_serviceendpoint_azurerm.stage : stage => {
      issuer  = endpoint.workload_identity_federation_issuer
      subject = endpoint.workload_identity_federation_subject
    }
  }
}

output "variable_group_ids" {
  value = { for stage, group in azuredevops_variable_group.stage : stage => group.id }
}

output "pipeline_ids" {
  value = {
    ci     = one(azuredevops_build_definition.ci[*].id)
    deploy = one(azuredevops_build_definition.deploy[*].id)
    pr     = one(azuredevops_build_definition.pr[*].id)
  }
}
