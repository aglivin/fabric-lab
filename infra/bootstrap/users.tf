locals {
  users_csv_path = coalesce(var.users_csv_path, "${path.module}/../../data/users.csv")
  user_rows      = csvdecode(file(local.users_csv_path))
  users          = { for row in local.user_rows : row.upn => row.display_name... }
  memberships    = { for row in local.user_rows : "${row.user_group}/${row.upn}" => row }
}

resource "random_password" "user" {
  for_each = local.users

  length      = 20
  special     = true
  min_lower   = 2
  min_upper   = 2
  min_numeric = 2
  min_special = 2
}

resource "azuread_user" "lab" {
  for_each = local.users

  user_principal_name   = each.key
  display_name          = each.value[0]
  mail_nickname         = split("@", each.key)[0]
  password              = random_password.user[each.key].result
  force_password_change = true
}

resource "azuread_group_member" "lab" {
  for_each = local.memberships

  group_object_id  = azuread_group.lab[each.value.user_group].object_id
  member_object_id = azuread_user.lab[each.value.upn].object_id
}
