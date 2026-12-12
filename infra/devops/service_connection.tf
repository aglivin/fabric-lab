resource "azuredevops_serviceendpoint_azurerm" "cicd" {
  project_id                             = azuredevops_project.lab.id
  service_endpoint_name                  = local.service_connection_name
  description                            = "fabric-lab-cicd via workload identity federation, tenant root scope, no subscription"
  service_endpoint_authentication_scheme = "WorkloadIdentityFederation"
  azurerm_spn_tenantid                   = var.tenant_id
  azurerm_management_group_id            = var.tenant_id
  azurerm_management_group_name          = "Tenant Root Group"

  credentials {
    serviceprincipalid = local.cicd_client_id
  }

  features {
    validate = false
  }
}

resource "azuredevops_serviceendpoint_azurerm" "stage" {
  for_each = local.deploy_stages

  project_id                             = azuredevops_project.lab.id
  service_endpoint_name                  = "sc-fabric-lab-${each.key}"
  description                            = "fabric-lab-cicd-${each.key} via workload identity federation, rights only on ws-fabriclab-${each.key}"
  service_endpoint_authentication_scheme = "WorkloadIdentityFederation"
  azurerm_spn_tenantid                   = var.tenant_id
  azurerm_management_group_id            = var.tenant_id
  azurerm_management_group_name          = "Tenant Root Group"

  credentials {
    serviceprincipalid = local.stage_sps[each.key].client_id
  }

  features {
    validate = false
  }
}

resource "azuredevops_check_branch_control" "stage_connection" {
  for_each = local.deploy_stages

  project_id           = azuredevops_project.lab.id
  display_name         = "Only main can use sc-fabric-lab-${each.key}"
  target_resource_id   = azuredevops_serviceendpoint_azurerm.stage[each.key].id
  target_resource_type = "endpoint"
  allowed_branches     = local.main_ref
  timeout              = 1440
}
