locals {
  deploy_stages = toset(["test", "prod"])
  stage_github_subjects = merge([
    for stage in local.deploy_stages : {
      (stage)              = { stage = stage, subject = "repo:${var.github_repo}:environment:${stage}" }
      "${stage}_immutable" = { stage = stage, subject = "repo:${var.github_repo_immutable}:environment:${stage}" }
    }
  ]...)
}

resource "azuread_application" "stage" {
  for_each = local.deploy_stages

  display_name     = "fabric-lab-cicd-${each.key}"
  sign_in_audience = "AzureADMyOrg"
}

resource "azuread_service_principal" "stage" {
  for_each = local.deploy_stages

  client_id = azuread_application.stage[each.key].client_id
}

resource "azuread_application_federated_identity_credential" "stage_github" {
  for_each = local.stage_github_subjects

  application_id = azuread_application.stage[each.value.stage].id
  display_name   = "github-${each.key}"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://token.actions.githubusercontent.com"
  subject        = each.value.subject
}

resource "azuread_application_federated_identity_credential" "stage_ado" {
  for_each = local.ado_stage_wif

  application_id = azuread_application.stage[each.key].id
  display_name   = "ado-sc-fabric-lab-${each.key}"
  description    = "Azure DevOps service connection sc-fabric-lab-${each.key} (infra/devops)"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = each.value.issuer
  subject        = each.value.subject
}

resource "azuread_group_member" "fabric_api_stage" {
  for_each = local.deploy_stages

  group_object_id  = azuread_group.fabric_api_principals.object_id
  member_object_id = azuread_service_principal.stage[each.key].object_id
}
