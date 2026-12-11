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
