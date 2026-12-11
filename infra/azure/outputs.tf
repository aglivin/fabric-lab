output "resource_group_name" {
  value = azurerm_resource_group.lab.name
}

output "sql_server_fqdn" {
  value = azurerm_mssql_server.lab.fully_qualified_domain_name
}

output "sql_database_name" {
  value = azapi_resource.sql_database.name
}

output "storage_account_name" {
  value = azurerm_storage_account.lab.name
}

output "adls_external_url" {
  value = "${local.adls_dfs_endpoint}/${azurerm_storage_container.external.name}"
}

output "fabric_workspace_id" {
  value = local.fabric_workspace_id
}

output "mirrored_database_id" {
  value = one(fabric_mirrored_database.sql[*].id)
}

output "next_steps" {
  value = local.workspace_identity == null ? join("\n", [
    "Workspace ${var.fabric_stage} has no workspace identity. Fabric links are skipped.",
    "1. Add identity = { type = \"SystemAssigned\" } to fabric_workspace.lab in infra/fabric and apply.",
    "2. Run terraform apply here again: it adds Storage Blob Data Reader, connections, shortcut, mirrored database.",
    ]) : join("\n", [
    "1. Run sql/seed.sql and sql/grant_fabric.sql (see README).",
    "2. Run scripts/start-mirroring.sh.",
  ])
}
