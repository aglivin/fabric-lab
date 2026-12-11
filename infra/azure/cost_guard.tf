data "azurerm_policy_definition" "allowed_resource_types" {
  name = "a08ec900-254a-4555-9bf5-e42af04b5c5c"
}

data "azurerm_policy_definition" "allowed_locations" {
  name = "e56962a6-4747-49cd-b67b-bf8b01975c4c"
}

resource "azurerm_consumption_budget_subscription" "lab" {
  name            = "budget-fabric-lab"
  subscription_id = local.subscription_scope
  amount          = var.budget_amount
  time_grain      = "Monthly"

  time_period {
    start_date = var.budget_start_date
  }

  dynamic "notification" {
    for_each = local.budget_notifications

    content {
      enabled        = true
      threshold      = notification.value.threshold
      threshold_type = notification.value.threshold_type
      operator       = "GreaterThanOrEqualTo"
      contact_emails = [var.budget_contact_email]
    }
  }
}

resource "azurerm_subscription_policy_assignment" "allowed_resource_types" {
  name                 = "fabric-lab-allowed-resource-types"
  display_name         = "fabric-lab: allowed resource types"
  subscription_id      = local.subscription_scope
  policy_definition_id = data.azurerm_policy_definition.allowed_resource_types.id

  parameters = jsonencode({
    listOfResourceTypesAllowed = { value = local.allowed_resource_types }
  })
}

resource "azurerm_subscription_policy_assignment" "allowed_locations" {
  name                 = "fabric-lab-allowed-locations"
  display_name         = "fabric-lab: allowed locations"
  subscription_id      = local.subscription_scope
  policy_definition_id = data.azurerm_policy_definition.allowed_locations.id

  parameters = jsonencode({
    listOfAllowedLocations = { value = var.allowed_locations }
  })
}

resource "azurerm_resource_group" "lab" {
  name     = "rg-fabric-lab"
  location = var.location

  depends_on = [
    azurerm_consumption_budget_subscription.lab,
    azurerm_subscription_policy_assignment.allowed_resource_types,
    azurerm_subscription_policy_assignment.allowed_locations,
  ]
}
