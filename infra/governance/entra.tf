data "azuread_users" "restricted" {
  user_principal_names = sort(distinct([
    for row in local.permissions : local.upn_by_user[row["User-ID"]] if contains(keys(local.upn_by_user), row["User-ID"])
  ]))
  ignore_missing = true
}

data "azuread_group" "usergroup" {
  for_each = local.usergroups

  display_name     = each.value
  security_enabled = true
}

locals {
  object_id_by_upn = { for user in data.azuread_users.restricted.users : lower(user.user_principal_name) => user.object_id }

  user_object_ids = {
    for user_id, upn in local.upn_by_user : user_id => local.object_id_by_upn[upn]
    if contains(keys(local.object_id_by_upn), upn)
  }

  restriction_group_ids = {
    for restriction, group in merge(azuread_group.restriction, data.azuread_group.restriction) : restriction => group.object_id
  }

  missing_in_entra = sort([
    for user_id in distinct([for row in local.permissions : row["User-ID"]]) : user_id
    if contains(keys(local.upn_by_user), user_id) && !contains(keys(local.user_object_ids), user_id)
  ])

  restriction_memberships = {
    for pair in distinct(flatten([
      for restriction, users in local.users_by_restriction : [
        for user in users : { restriction = restriction, user = user } if contains(keys(local.user_object_ids), user)
      ]
    ])) : "${pair.restriction}/${pair.user}" => pair
  }
}

resource "azuread_group" "restriction" {
  for_each = local.owns_restriction_groups ? local.restrictions : toset([])

  display_name     = "gov-${lower(each.value)}"
  description      = "Members of Restriction ${each.value} in TR_AUTH_PERMISSIONS. Managed by infra/governance."
  security_enabled = true
  mail_enabled     = false
}

data "azuread_group" "restriction" {
  for_each = local.owns_restriction_groups ? toset([]) : local.restrictions

  display_name     = "gov-${lower(each.value)}"
  security_enabled = true
}

resource "azuread_group_member" "restriction" {
  for_each = local.owns_restriction_groups ? local.restriction_memberships : {}

  group_object_id  = azuread_group.restriction[each.value.restriction].object_id
  member_object_id = local.user_object_ids[each.value.user]
}
