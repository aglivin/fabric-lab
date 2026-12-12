mock_provider "azuread" {}

mock_provider "fabric" {}

override_data {
  target = data.terraform_remote_state.fabric
  values = {
    outputs = {
      workspace_ids = {
        dev  = "11111111-1111-1111-1111-111111111111"
        test = "11111111-1111-1111-1111-222222222222"
        prod = "11111111-1111-1111-1111-333333333333"
      }
      lakehouse_ids = {
        "dev/lh_gold"  = "22222222-2222-2222-2222-111111111111"
        "test/lh_gold" = "22222222-2222-2222-2222-222222222222"
        "prod/lh_gold" = "22222222-2222-2222-2222-333333333333"
      }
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
      }
    ]
  }
}

override_data {
  target = data.azuread_group.usergroup
  values = {
    object_id = "33333333-3333-3333-3333-333333333333"
  }
}

override_data {
  target = data.azuread_group.restriction
  values = {
    object_id = "44444444-4444-4444-4444-444444444444"
  }
}

run "stage_reads_groups_and_targets_its_own_workspace" {
  command = plan

  module {
    source = "../../infra/governance"
  }

  expect_failures = [check.onelake_role_combination]

  assert {
    condition     = contains(["test", "prod"], output.stage)
    error_message = "Run this suite with TF_WORKSPACE=test or TF_WORKSPACE=prod."
  }

  assert {
    condition     = length(azuread_group.restriction) == 0 && length(azuread_group_member.restriction) == 0
    error_message = "The gov- groups are tenant-wide; only the dev stage may create them."
  }

  assert {
    condition     = one(module.onelake_roles.roles["GovRSalesAt"].member_object_ids) == "44444444-4444-4444-4444-444444444444"
    error_message = "Shared roles must use the existing gov- group."
  }

  assert {
    condition     = toset(keys(fabric_workspace_role_assignment.fact_view)) == toset(["g-dq-stewards", "g-sales-at", "g-sales-de", "g-viewers"])
    error_message = "infra/fabric gives stewards a role in dev only, so this stack must add the Viewer role."
  }

  assert {
    condition = alltrue([
      for role in fabric_onelake_data_access_security.gold :
      role.workspace_id == { test = "11111111-1111-1111-1111-222222222222", prod = "11111111-1111-1111-1111-333333333333" }[output.stage]
      && role.item_id == { test = "22222222-2222-2222-2222-222222222222", prod = "22222222-2222-2222-2222-333333333333" }[output.stage]
    ])
    error_message = "Roles must target the workspace and lakehouse of the selected stage."
  }

  assert {
    condition     = length(fabric_onelake_data_access_security.gold) == 19
    error_message = "Expected 19 OneLake roles per stage."
  }
}
