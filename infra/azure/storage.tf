resource "azurerm_storage_account" "lab" {
  name                            = "stfabriclab${local.name_suffix}"
  resource_group_name             = azurerm_resource_group.lab.name
  location                        = azurerm_resource_group.lab.location
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  access_tier                     = "Hot"
  is_hns_enabled                  = true
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  min_tls_version                 = "TLS1_2"
  public_network_access_enabled   = true
  allow_nested_items_to_be_public = false
}

resource "azurerm_role_assignment" "current_user_blob_contributor" {
  scope                = azurerm_storage_account.lab.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_storage_container" "external" {
  name                  = "external"
  storage_account_id    = azurerm_storage_account.lab.id
  container_access_type = "private"
}

resource "azurerm_storage_blob" "sales" {
  name                   = "sales/sales.csv"
  storage_account_name   = azurerm_storage_account.lab.name
  storage_container_name = azurerm_storage_container.external.name
  type                   = "Block"
  source                 = "${path.module}/${var.sales_csv_path}"
  content_md5            = filemd5("${path.module}/${var.sales_csv_path}")
  content_type           = "text/csv"

  depends_on = [azurerm_role_assignment.current_user_blob_contributor]
}
