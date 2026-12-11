terraform {
  required_version = ">= 1.9"

  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "~> 1.16"
    }
  }
}

locals {
  data_dir    = "${path.module}/../../data"
  permissions = csvdecode(file("${local.data_dir}/TR_AUTH_PERMISSIONS.csv"))
  directory   = csvdecode(file("${local.data_dir}/user_directory.csv"))
}

module "onelake_roles" {
  source = "../../infra/governance/modules/onelake_roles"

  permissions                  = local.permissions
  tenant_id                    = "00000000-0000-0000-0000-000000000000"
  user_object_ids              = { for row in local.directory : row.user_id => "oid-${row.user_id}" }
  restriction_group_object_ids = { for restriction in distinct([for row in local.permissions : row["Restriction"]]) : restriction => "oid-gov-${lower(restriction)}" }
  dimension_values             = jsondecode(file("${path.module}/../../infra/governance/dimension_values.json"))
}

output "data_access_roles_json" {
  value = module.onelake_roles.data_access_roles_json
}

output "conflicting_users" {
  value = module.onelake_roles.conflicting_users
}

output "oversized_rules" {
  value = module.onelake_roles.oversized_rules
}
