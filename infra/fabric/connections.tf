resource "fabric_connection" "open_meteo" {
  display_name                      = "conn-open-meteo-anon"
  connectivity_type                 = "ShareableCloud"
  privacy_level                     = "Public"
  allow_connection_usage_in_gateway = false

  connection_details = {
    type            = "RestService"
    creation_method = "RestService.Contents"
    parameters = [
      { name = "baseUrl", value = "https://api.open-meteo.com/" },
    ]
  }

  credential_details = {
    credential_type       = "Anonymous"
    connection_encryption = "NotEncrypted"
    single_sign_on_type   = "None"
  }
}

resource "fabric_connection_role_assignment" "open_meteo_cicd" {
  connection_id = fabric_connection.open_meteo.id
  role          = "Owner"

  principal = {
    id   = local.bootstrap.cicd_sp_object_id
    type = "ServicePrincipal"
  }

  lifecycle {
    ignore_changes = [principal.type]
  }
}
