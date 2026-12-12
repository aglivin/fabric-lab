variables {
  tenant_id                    = "00000000-0000-0000-0000-000000000000"
  user_object_ids              = { U1 = "oid-U1" }
  restriction_group_object_ids = { R_TEST = "oid-gov-r_test" }
  dimension_values = {
    company_code = ["AT01"]
    sales_org    = ["A+10", "AB10", "A.10", "A[1]"]
    sales_office = ["AT101"]
  }
}

run "unknown_operator_is_rejected" {
  command = plan

  module {
    source = "../../infra/governance/modules/onelake_roles"
  }

  variables {
    permissions = [
      { "Permission-ID" = "P1", "User-ID" = "U1", "Restriction" = "R_TEST", "Criterion" = "CompanyCode", "Operator" = "NE", "First Value" = "AT01", "Second Values" = "" },
    ]
  }

  expect_failures = [var.permissions]
}

run "only_the_star_is_a_wildcard" {
  command = plan

  module {
    source = "../../infra/governance/modules/onelake_roles"
  }

  variables {
    permissions = [
      { "Permission-ID" = "P1", "User-ID" = "U1", "Restriction" = "R_TEST", "Criterion" = "SalesOrg", "Operator" = "CP", "First Value" = "A+*", "Second Values" = "" },
      { "Permission-ID" = "P2", "User-ID" = "U1", "Restriction" = "R_TEST", "Criterion" = "SalesOrg", "Operator" = "CP", "First Value" = "*[1]", "Second Values" = "" },
    ]
  }

  assert {
    condition     = endswith(output.roles["GovRTest"].rows["/Tables/dbo/sales"], "WHERE (sales_org IN ('A+10') OR sales_org IN ('A[1]'))")
    error_message = "CP must treat + and brackets as literal characters, as fabriclab_lib.scope does."
  }
}
