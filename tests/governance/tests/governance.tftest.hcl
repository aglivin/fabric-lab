mock_provider "azuread" {}

mock_provider "fabric" {}

override_data {
  target = data.terraform_remote_state.fabric
  values = {
    outputs = {
      workspace_ids = { dev = "11111111-1111-1111-1111-111111111111" }
      lakehouse_ids = { "dev/lh_gold" = "22222222-2222-2222-2222-222222222222" }
    }
  }
}

override_data {
  target = data.azuread_users.restricted
  values = {
    users = [
      for row in csvdecode(file("../../data/user_directory.csv")) : {
        user_principal_name = row.upn
        object_id           = format("00000000-0000-0000-0000-%012d", tonumber(trimprefix(row.user_id, "USR")))
      } if row.user_id != "USR0003"
    ]
  }
}

override_data {
  target = data.azuread_group.usergroup
  values = {
    object_id = "33333333-3333-3333-3333-333333333333"
  }
}

run "one_group_per_restriction" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition = toset([for group in azuread_group.restriction : group.display_name]) == toset([
      "gov-r_controlling_all", "gov-r_dq_steward", "gov-r_sales_at", "gov-r_sales_de", "gov-r_viewer_office",
    ])
    error_message = "Expected exactly one gov- group per Restriction."
  }
}

run "between_expands_to_known_values" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = strcontains(module.onelake_roles.roles["GovRSalesDe"].rows["/Tables/dbo/sales"], "(company_code IN ('DE01', 'DE02'))")
    error_message = "BT must expand to an IN list of known values inside the inclusive range."
  }

  assert {
    condition = alltrue([
      for role in module.onelake_roles.roles : alltrue([
        for rule in values(role.rows) : length(regexall("[<>]", rule)) == 0 && !strcontains(rule, "FALSE")
      ])
    ])
    error_message = "OneLake rejects range operators on strings and a bare FALSE (InvalidRLSPredicate)."
  }

  assert {
    condition     = strcontains(module.onelake_roles.roles["GovRSalesAt"].rows["/Tables/dbo/sales"], "sales_org IN ('AT10')")
    error_message = "CP must expand to an IN list of known values."
  }
}

run "unmapped_user_excluded" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = contains(output.unmapped_users, "USR0040")
    error_message = "USR0040 has no user_directory row and must be reported."
  }

  assert {
    condition     = tolist(output.missing_in_entra) == tolist(["USR0003"])
    error_message = "USR0003 is mapped but absent in Entra and must be reported."
  }

  assert {
    condition     = length([for key in keys(azuread_group_member.restriction) : key if endswith(key, "/USR0040") || endswith(key, "/USR0003")]) == 0
    error_message = "Unresolved users must not become group members."
  }

  assert {
    condition     = !contains(module.onelake_roles.roles["GovRSalesDe"].users, "USR0003")
    error_message = "Unresolved users must not appear in OneLake roles."
  }
}

run "kpi_hides_columns" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition = (
      !contains(module.onelake_roles.roles["GovRSalesDe"].columns["/Tables/dbo/sales"], "cost_of_sales_eur")
      && contains(module.onelake_roles.roles["GovRSalesDe"].columns["/Tables/dbo/sales"], "material_margin_eur")
    )
    error_message = "R_SALES_DE grants MATERIAL_MARGIN only."
  }

  assert {
    condition = length(setintersection(
      toset(module.onelake_roles.roles["GovRDqSteward"].columns["/Tables/dbo/sales"]),
      toset(["cost_of_sales_eur", "material_margin_eur"]),
    )) == 0
    error_message = "R_DQ_STEWARD has no cost KPI and must not see cost columns."
  }

  assert {
    condition     = length(fabric_onelake_data_access_security.gold) == length(module.onelake_roles.roles)
    error_message = "Every rendered role must become a fabric_onelake_data_access_security resource."
  }
}

run "shared_role_uses_group_variant_role_uses_users" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = module.onelake_roles.roles["GovRSalesAt"].shared && !module.onelake_roles.roles["GovRViewerOfficeUSR0001"].shared
    error_message = "Homogeneous restrictions share one role; per-user rows get one role per variant."
  }

  assert {
    condition     = module.onelake_roles.roles["GovRViewerOfficeUSR0001"].member_object_ids == ["00000000-0000-0000-0000-000000000001"]
    error_message = "Variant roles must list the users directly."
  }
}

run "fact_view_viewers_skip_existing_assignments" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = toset(keys(fabric_workspace_role_assignment.fact_view)) == toset(["g-sales-at", "g-sales-de", "g-viewers"])
    error_message = "Only usergroups without an infra/fabric assignment get a Viewer role."
  }
}

run "customer_id_only_for_controlling" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition = [
      for name, role in module.onelake_roles.roles : name if contains(role.columns["/Tables/dbo/sales"], "customer_id")
    ] == ["GovRControllingAll"]
    error_message = "Only the controlling role may read customer_id."
  }
}

run "dev_state_keeps_its_addresses" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = output.stage == "dev" && length(azuread_group.restriction) == 5 && length(azuread_group_member.restriction) > 0
    error_message = "The default Terraform workspace must stay the dev stage and own the gov- groups."
  }

  assert {
    condition     = length(data.azuread_group.restriction) == 0
    error_message = "The dev stage must not look up the groups that it creates."
  }
}
