resource "fabric_tenant_setting" "git_cross_geo" {
  count = var.repo_seeded ? 1 : 0

  setting_name = "GitIntegrationCrossGeoTenantSwitch"
  enabled      = true
}

resource "fabric_workspace_git" "ado" {
  count = var.repo_seeded ? 1 : 0

  depends_on = [fabric_tenant_setting.git_cross_geo]

  workspace_id            = local.workspace_ids["ado"]
  initialization_strategy = "PreferRemote"

  git_provider_details = {
    git_provider_type = "AzureDevOps"
    organization_name = var.ado_org_name
    project_name      = azuredevops_project.lab.name
    repository_name   = azuredevops_git_repository.lab.name
    branch_name       = var.fabric_git_branch
    directory_name    = var.fabric_git_directory
  }

  git_credentials = {
    source = "Automatic"
  }
}
