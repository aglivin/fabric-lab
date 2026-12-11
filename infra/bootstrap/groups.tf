locals {
  lab_groups = toset([
    "g-sales-at",
    "g-sales-de",
    "g-controlling-all",
    "g-dq-stewards",
    "g-viewers",
  ])
}

resource "azuread_group" "lab" {
  for_each = local.lab_groups

  display_name     = each.value
  security_enabled = true
  mail_enabled     = false
}

resource "azuread_group" "fabric_api_principals" {
  display_name     = "sg-fabric-api-principals"
  description      = "Service principals allowed to use Fabric APIs"
  security_enabled = true
  mail_enabled     = false
}

resource "azuread_group_member" "fabric_api_cicd" {
  group_object_id  = azuread_group.fabric_api_principals.object_id
  member_object_id = azuread_service_principal.cicd.object_id
}
