locals {
  tables = sort(keys(var.base_columns))

  rows_by_assignment = {
    for row in var.permissions : "${row["Restriction"]}|${row["User-ID"]}" => row...
  }

  signature_by_assignment = {
    for key, rows in local.rows_by_assignment : key => join(";", sort([
      for row in rows : join(",", [row["Criterion"], row["Operator"], row["First Value"], row["Second Values"]])
    ]))
  }

  assignment_by_variant = {
    for key, signature in local.signature_by_assignment :
    "${split("|", key)[0]}|${signature}" => key...
  }

  variant_count_by_restriction = {
    for variant in keys(local.assignment_by_variant) : split("|", variant)[0] => variant...
  }

  variants = {
    for variant, assignments in local.assignment_by_variant : variant => {
      restriction = split("|", variant)[0]
      shared      = length(local.variant_count_by_restriction[split("|", variant)[0]]) == 1
      users       = sort([for key in assignments : split("|", key)[1] if contains(keys(var.user_object_ids), split("|", key)[1])])
      rows        = local.rows_by_assignment[assignments[0]]
    }
  }

  usable_variants = {
    for variant, spec in local.variants : variant => spec
    if length(spec.users) > 0 && anytrue([for row in spec.rows : contains(keys(var.dimension_columns), row["Criterion"])])
  }

  role_specs = {
    for variant, spec in local.usable_variants :
    "Gov${replace(title(lower(replace(spec.restriction, "_", " "))), " ", "")}${spec.shared ? "" : spec.users[0]}" => spec
  }

  predicate_by_role = {
    for name, spec in local.role_specs : name => join(" AND ", [
      for criterion in sort(keys(var.dimension_columns)) : format("(%s)", join(" OR ", [
        for row in spec.rows : (
          row["Operator"] == "EQ" ? format("%s = '%s'", var.dimension_columns[criterion], replace(row["First Value"], "'", "''")) :
          length(local.matched_values[criterion][jsonencode(row)]) == 0 ? format("(%s IS NULL AND %s IS NOT NULL)", var.dimension_columns[criterion], var.dimension_columns[criterion]) :
          format("%s IN (%s)", var.dimension_columns[criterion], join(", ", [
            for value in local.matched_values[criterion][jsonencode(row)] : format("'%s'", replace(value, "'", "''"))
          ]))
        ) if row["Criterion"] == criterion
      ]))
      if anytrue([for row in spec.rows : row["Criterion"] == criterion])
    ])
  }

  matched_values = {
    for criterion, column in var.dimension_columns : criterion => {
      for row in var.permissions : jsonencode(row) => [
        for value in var.dimension_values[column] : value
        if(
          row["Operator"] == "BT"
          ? sort([row["First Value"], value])[0] == row["First Value"] && sort([value, row["Second Values"]])[0] == value
          : can(regex(format("^%s$", replace(replace(row["First Value"], "/[.+?^$(){}|\\[\\]\\\\]/", "\\$0"), "*", ".*")), value))
        )
      ] if row["Criterion"] == criterion && row["Operator"] != "EQ"
    }
  }

  kpis_by_role = {
    for name, spec in local.role_specs : name => toset([
      for row in spec.rows : row["First Value"] if row["Criterion"] == "KPI" && row["Operator"] == "EQ"
    ])
  }

  hidden_columns_by_role = {
    for name, spec in local.role_specs : name => {
      for table in local.tables : table => contains(var.unmasked_restrictions, spec.restriction) ? [] : lookup(var.masked_columns, table, [])
    }
  }

  columns_by_role = {
    for name, spec in local.role_specs : name => {
      for table in local.tables : table => concat(
        [for column in var.base_columns[table] : column if !contains(local.hidden_columns_by_role[name][table], column)],
        [for kpi in sort(keys(var.kpi_columns)) : var.kpi_columns[kpi] if contains(local.kpis_by_role[name], kpi)],
      )
    }
  }

  roles = {
    for name, spec in local.role_specs : name => {
      restriction = spec.restriction
      shared      = spec.shared
      users       = spec.users
      member_object_ids = (
        spec.shared
        ? [var.restriction_group_object_ids[spec.restriction]]
        : [for user in spec.users : var.user_object_ids[user]]
      )
      table_paths = [for table in local.tables : "/Tables/${var.schema_name}/${table}"]
      rows = {
        for table in local.tables : "/Tables/${var.schema_name}/${table}" =>
        "SELECT * FROM ${var.schema_name}.${table} WHERE ${local.predicate_by_role[name]}"
      }
      columns = {
        for table in local.tables : "/Tables/${var.schema_name}/${table}" => local.columns_by_role[name][table]
      }
    }
  }

  roles_by_user = {
    for pair in flatten([for name, role in local.roles : [for user in role.users : { user = user, role = name }]]) :
    pair.user => pair.role...
  }

  conflicting_users = sort([
    for user, names in local.roles_by_user : user
    if length(distinct([for name in names : jsonencode(local.columns_by_role[name])])) > 1
  ])

  oversized_rules = sort(flatten([
    for name, role in local.roles : [for path, value in role.rows : "${name}:${path}" if length(value) > 1000]
  ]))

  data_access_roles = {
    value = [
      for name in sort(keys(local.roles)) : {
        name = name
        decisionRules = [{
          effect = "Permit"
          permission = [
            { attributeName = "Path", attributeValueIncludedIn = local.roles[name].table_paths },
            { attributeName = "Action", attributeValueIncludedIn = ["Read"] },
          ]
          constraints = {
            rows = [for path in local.roles[name].table_paths : { tablePath = path, value = local.roles[name].rows[path] }]
            columns = [
              for path in local.roles[name].table_paths : {
                tablePath    = path
                columnNames  = local.roles[name].columns[path]
                columnEffect = "Permit"
                columnAction = ["Read"]
              }
            ]
          }
        }]
        members = {
          microsoftEntraMembers = [
            for object_id in local.roles[name].member_object_ids : { tenantId = var.tenant_id, objectId = object_id }
          ]
        }
      }
    ]
  }
}
