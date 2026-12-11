output "workspace_ids" {
  value = { for key, workspace in fabric_workspace.lab : key => workspace.id }
}

output "lakehouse_ids" {
  value = { for key, lakehouse in fabric_lakehouse.lab : key => lakehouse.id }
}

output "warehouse_ids" {
  value = { for stage, warehouse in fabric_warehouse.wh_gold : stage => warehouse.id }
}

output "eventhouse_ids" {
  value = { for stage, eventhouse in fabric_eventhouse.eh_telemetry : stage => eventhouse.id }
}

output "kql_database_ids" {
  value = { for stage, database in fabric_kql_database.kqldb_telemetry : stage => database.id }
}

output "domain_id" {
  value = fabric_domain.sales_quality.id
}

output "open_meteo_connection_id" {
  value = fabric_connection.open_meteo.id
}
