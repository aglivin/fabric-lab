locals {
  fabric_outputs      = data.terraform_remote_state.fabric.outputs
  fabric_workspace_id = local.fabric_outputs.workspace_ids[var.fabric_stage]
  fabric_bronze_id    = local.fabric_outputs.lakehouse_ids["${var.fabric_stage}/lh_bronze"]
  workspace_identity  = try(data.fabric_workspace.stage.identity.service_principal_id, null)
  fabric_links_count  = local.workspace_identity == null ? 0 : 1
  adls_dfs_endpoint   = trimsuffix(azurerm_storage_account.lab.primary_dfs_endpoint, "/")
}

data "fabric_workspace" "stage" {
  id = local.fabric_workspace_id
}

resource "azurerm_role_assignment" "workspace_identity_blob_reader" {
  count = local.fabric_links_count

  scope                = azurerm_storage_account.lab.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = local.workspace_identity
  principal_type       = "ServicePrincipal"
}

resource "fabric_connection" "adls" {
  count = local.fabric_links_count

  display_name      = "conn-adls-fabric-lab"
  connectivity_type = "ShareableCloud"
  privacy_level     = "Organizational"

  connection_details = {
    type            = "AzureDataLakeStorage"
    creation_method = "AzureDataLakeStorage"
    parameters = [
      { name = "server", value = local.adls_dfs_endpoint },
      { name = "path", value = azurerm_storage_container.external.name },
    ]
  }

  credential_details = {
    credential_type = "WorkspaceIdentity"
  }

  depends_on = [azurerm_role_assignment.workspace_identity_blob_reader]
}

resource "fabric_shortcut" "external" {
  count = local.fabric_links_count

  workspace_id = local.fabric_workspace_id
  item_id      = local.fabric_bronze_id
  path         = "Files"
  name         = "external"

  target = {
    adls_gen2 = {
      location      = local.adls_dfs_endpoint
      subpath       = "/${azurerm_storage_container.external.name}"
      connection_id = fabric_connection.adls[0].id
    }
  }
}

resource "fabric_connection" "sql" {
  count = local.fabric_links_count

  display_name      = "conn-sql-fabric-lab"
  connectivity_type = "ShareableCloud"
  privacy_level     = "Organizational"

  connection_details = {
    type            = "SQL"
    creation_method = "Sql"
    parameters = [
      { name = "server", value = azurerm_mssql_server.lab.fully_qualified_domain_name },
      { name = "database", value = azapi_resource.sql_database.name },
    ]
  }

  credential_details = {
    credential_type       = "WorkspaceIdentity"
    connection_encryption = "Encrypted"
  }
}

resource "fabric_mirrored_database" "sql" {
  count = local.fabric_links_count

  display_name              = "md_sqldb_fabric_lab"
  workspace_id              = local.fabric_workspace_id
  format                    = "Default"
  definition_update_enabled = false

  definition = {
    "mirroring.json" = {
      source = "${path.module}/templates/mirroring.json.tmpl"
      tokens = {
        CONNECTION_ID = fabric_connection.sql[0].id
        DATABASE      = azapi_resource.sql_database.name
      }
    }
  }
}

resource "fabric_workspace_role_assignment" "sql_server_identity" {
  count = local.fabric_links_count

  workspace_id = local.fabric_workspace_id
  role         = "Contributor"

  principal = {
    id   = azurerm_mssql_server.lab.identity[0].principal_id
    type = "ServicePrincipal"
  }
}
