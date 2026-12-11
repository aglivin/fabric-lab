locals {
  subscription_scope = "/subscriptions/${var.subscription_id}"
  name_suffix        = substr(sha1(var.subscription_id), 0, 6)

  allowed_resource_types = [
    "Microsoft.Resources/resourceGroups",
    "Microsoft.Consumption/budgets",
    "Microsoft.Authorization/policyAssignments",
    "Microsoft.Authorization/roleAssignments",
    "Microsoft.Sql/servers",
    "Microsoft.Sql/servers/databases",
    "Microsoft.Sql/servers/firewallRules",
    "Microsoft.Sql/servers/connectionPolicies",
    "Microsoft.Sql/servers/administrators",
    "Microsoft.Sql/servers/azureADOnlyAuthentications",
    "Microsoft.Storage/storageAccounts",
    "Microsoft.Storage/storageAccounts/blobServices",
    "Microsoft.Storage/storageAccounts/blobServices/containers",
  ]

  budget_notifications = {
    actual_50      = { threshold = 50, threshold_type = "Actual" }
    actual_80      = { threshold = 80, threshold_type = "Actual" }
    actual_100     = { threshold = 100, threshold_type = "Actual" }
    forecasted_100 = { threshold = 100, threshold_type = "Forecasted" }
  }
}
