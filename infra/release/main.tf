data "terraform_remote_state" "fabric" {
  backend = "local"

  config = {
    path = "${path.module}/../fabric/terraform.tfstate"
  }
}

locals {
  workspace_ids  = data.terraform_remote_state.fabric.outputs.workspace_ids
  lakehouse_ids  = data.terraform_remote_state.fabric.outputs.lakehouse_ids
  domain_id      = data.terraform_remote_state.fabric.outputs.domain_id
  pipeline_stage = { dev = "Development", test = "Test", prod = "Production" }
  folders        = toset(["ingest", "transform", "serve"])
}

resource "fabric_deployment_pipeline" "fabriclab" {
  display_name = "dp-fabriclab"
  description  = "dev to test to prod"

  stages = [
    for key in ["dev", "test", "prod"] : {
      display_name = local.pipeline_stage[key]
      description  = "${local.pipeline_stage[key]} stage"
      is_public    = key == "prod"
      workspace_id = local.workspace_ids[key]
    }
  ]
}

resource "fabric_folder" "dev" {
  for_each = local.folders

  display_name = each.key
  workspace_id = local.workspace_ids["dev"]
}

resource "fabric_shortcut" "silver_to_bronze_sales" {
  name         = "sales_bronze"
  path         = "Tables/dbo"
  workspace_id = local.workspace_ids["dev"]
  item_id      = local.lakehouse_ids["dev/lh_silver"]

  target = {
    onelake = {
      workspace_id = local.workspace_ids["dev"]
      item_id      = local.lakehouse_ids["dev/lh_bronze"]
      path         = "Tables/dbo/sales"
    }
  }
}

resource "fabric_tag" "lab" {
  for_each = toset(["certified-source", "pii", "synthetic"])

  display_name = each.key

  scope = {
    type      = "Domain"
    domain_id = local.domain_id
  }
}

resource "fabric_connection" "github" {
  count = var.github_pat == null ? 0 : 1

  display_name      = "conn-github-fabric-lab"
  connectivity_type = "ShareableCloud"
  privacy_level     = "Organizational"

  connection_details = {
    type            = "GitHubSourceControl"
    creation_method = "GitHubSourceControl.Contents"
    parameters = [
      {
        name  = "url"
        value = var.github_repository_url
      }
    ]
  }

  credential_details = {
    credential_type       = "Key"
    connection_encryption = "NotEncrypted"
    single_sign_on_type   = "None"
    key_credentials = {
      key_wo         = var.github_pat
      key_wo_version = 1
    }
  }
}

resource "fabric_workspace_git" "dev" {
  count = var.github_pat == null ? 0 : 1

  workspace_id            = local.workspace_ids["dev"]
  initialization_strategy = "PreferRemote"

  git_provider_details = {
    git_provider_type = "GitHub"
    owner_name        = "aglivin"
    repository_name   = "fabric-lab"
    branch_name       = "main"
    directory_name    = "/workspace"
  }

  git_credentials = {
    source        = "ConfiguredConnection"
    connection_id = fabric_connection.github[0].id
  }
}
