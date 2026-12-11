locals {
  power_bi_client_id = "00000009-0000-0000-c000-000000000000"
  preauthorized_client_ids = toset([
    "04b07795-8ddb-461a-bbee-02f9e1bf7b46",
    local.power_bi_client_id,
    "871c010f-5e61-4fb1-83ac-98610a7e9110",
  ])
  github_subjects = {
    main           = "repo:${var.github_repo}:ref:refs/heads/main"
    prod           = "repo:${var.github_repo}:environment:prod"
    test           = "repo:${var.github_repo}:environment:test"
    main_immutable = "repo:${var.github_repo_immutable}:ref:refs/heads/main"
    prod_immutable = "repo:${var.github_repo_immutable}:environment:prod"
    test_immutable = "repo:${var.github_repo_immutable}:environment:test"
    dev_immutable  = "repo:${var.github_repo_immutable}:environment:dev"
  }
}

data "azuread_application_published_app_ids" "well_known" {}

data "azuread_service_principal" "power_bi" {
  client_id = local.power_bi_client_id
}

data "azuread_service_principal" "msgraph" {
  client_id = data.azuread_application_published_app_ids.well_known.result["MicrosoftGraph"]
}

resource "random_uuid" "access_scope" {}

resource "azuread_application" "tf_user" {
  display_name     = "fabric-terraform-user"
  identifier_uris  = ["api://fabric_terraform_provider"]
  sign_in_audience = "AzureADMyOrg"

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = random_uuid.access_scope.result
      value                      = "access"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Microsoft Fabric Terraform Provider"
      admin_consent_description  = "Allows connection to backend services for Microsoft Fabric Terraform Provider"
      user_consent_display_name  = "Microsoft Fabric Terraform Provider"
      user_consent_description   = "Allows connection to backend services for Microsoft Fabric Terraform Provider"
    }
  }

  required_resource_access {
    resource_app_id = local.power_bi_client_id

    dynamic "resource_access" {
      for_each = toset(var.power_bi_delegated_scopes)
      content {
        id   = data.azuread_service_principal.power_bi.oauth2_permission_scope_ids[resource_access.value]
        type = "Scope"
      }
    }
  }

  required_resource_access {
    resource_app_id = data.azuread_service_principal.msgraph.client_id

    resource_access {
      id   = data.azuread_service_principal.msgraph.oauth2_permission_scope_ids["User.Read"]
      type = "Scope"
    }
  }
}

resource "azuread_service_principal" "tf_user" {
  client_id = azuread_application.tf_user.client_id
}

resource "azuread_application_pre_authorized" "tf_user" {
  for_each = local.preauthorized_client_ids

  application_id       = azuread_application.tf_user.id
  authorized_client_id = each.value
  permission_ids       = [random_uuid.access_scope.result]
}

resource "azuread_application" "cicd" {
  display_name     = "fabric-lab-cicd"
  sign_in_audience = "AzureADMyOrg"
}

resource "azuread_service_principal" "cicd" {
  client_id = azuread_application.cicd.client_id
}

resource "azuread_application_federated_identity_credential" "github" {
  for_each = local.github_subjects

  application_id = azuread_application.cicd.id
  display_name   = "github-${each.key}"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://token.actions.githubusercontent.com"
  subject        = each.value
}
