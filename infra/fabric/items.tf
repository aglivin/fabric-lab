locals {
  lakehouse_names = ["lh_bronze", "lh_silver", "lh_gold"]
  lakehouses = {
    for pair in setproduct(local.stages, local.lakehouse_names) : "${pair[0]}/${pair[1]}" => {
      stage = pair[0]
      name  = pair[1]
    }
  }
}

resource "fabric_lakehouse" "lab" {
  for_each = local.lakehouses

  display_name = each.value.name
  workspace_id = fabric_workspace.lab[each.value.stage].id

  configuration = {
    enable_schemas = true
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "fabric_warehouse" "wh_gold" {
  for_each = local.stages

  display_name = "wh_gold"
  workspace_id = fabric_workspace.lab[each.key].id

  lifecycle {
    prevent_destroy = true
  }
}

resource "fabric_eventhouse" "eh_telemetry" {
  for_each = local.stages

  display_name = "eh_telemetry"
  workspace_id = fabric_workspace.lab[each.key].id

  lifecycle {
    prevent_destroy = true
  }
}

resource "fabric_kql_database" "kqldb_telemetry" {
  for_each = local.stages

  display_name = "kqldb_telemetry"
  workspace_id = fabric_workspace.lab[each.key].id

  configuration = {
    database_type = "ReadWrite"
    eventhouse_id = fabric_eventhouse.eh_telemetry[each.key].id
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "fabric_spark_custom_pool" "small" {
  for_each = local.stages

  workspace_id = fabric_workspace.lab[each.key].id
  name         = "pool_small"
  type         = "Workspace"
  node_family  = "MemoryOptimized"
  node_size    = "Small"

  auto_scale = {
    enabled        = true
    min_node_count = 1
    max_node_count = 3
  }

  dynamic_executor_allocation = {
    enabled       = true
    min_executors = 1
    max_executors = 2
  }
}

resource "fabric_environment" "env_spark" {
  for_each = local.stages

  display_name = "env_spark"
  workspace_id = fabric_workspace.lab[each.key].id
}

resource "fabric_spark_environment_settings" "env_spark" {
  for_each = local.stages

  workspace_id       = fabric_workspace.lab[each.key].id
  environment_id     = fabric_environment.env_spark[each.key].id
  publication_status = "Published"

  pool = {
    name = fabric_spark_custom_pool.small[each.key].name
    type = "Workspace"
  }
}

resource "fabric_variable_library" "vl_settings" {
  for_each = local.stages

  display_name = "vl_settings"
  workspace_id = fabric_workspace.lab[each.key].id
}

resource "fabric_sql_database" "sqldb_app" {
  for_each = local.stages

  display_name = "sqldb_app"
  workspace_id = fabric_workspace.lab[each.key].id

  lifecycle {
    prevent_destroy = true
  }
}
