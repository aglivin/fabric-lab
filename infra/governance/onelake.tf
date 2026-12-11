module "onelake_roles" {
  source = "./modules/onelake_roles"

  permissions                  = local.permissions
  user_object_ids              = local.user_object_ids
  restriction_group_object_ids = { for restriction, group in azuread_group.restriction : restriction => group.object_id }
  dimension_values             = local.dimension_values
  tenant_id                    = var.tenant_id
}

resource "fabric_onelake_data_access_security" "gold" {
  for_each = var.manage_onelake_roles ? module.onelake_roles.roles : {}

  workspace_id = local.workspace_id
  item_id      = local.lakehouse_id
  role_name    = each.key
  kind         = "Policy"

  decision_rules = [
    {
      effect = "Permit"
      permission = [
        {
          attribute_name              = "Path"
          attribute_value_included_in = each.value.table_paths
        },
        {
          attribute_name              = "Action"
          attribute_value_included_in = ["Read"]
        },
      ]
      constraints = {
        rows = [for path in each.value.table_paths : { table_path = path, value = each.value.rows[path] }]
        columns = [
          for path in each.value.table_paths : {
            table_path    = path
            column_names  = each.value.columns[path]
            column_effect = "Permit"
            column_action = ["Read"]
          }
        ]
      }
    }
  ]

  members = {
    microsoft_entra_members = [
      for object_id in each.value.member_object_ids : { tenant_id = var.tenant_id, object_id = object_id }
    ]
  }
}

check "onelake_rule_length" {
  assert {
    condition     = length(module.onelake_roles.oversized_rules) == 0
    error_message = "Row rules above 1000 characters: ${join(", ", module.onelake_roles.oversized_rules)}"
  }
}

check "onelake_role_combination" {
  assert {
    condition     = length(module.onelake_roles.conflicting_users) == 0
    error_message = "Users in several roles with different column sets get query errors in OneLake: ${join(", ", module.onelake_roles.conflicting_users)}"
  }
}
