resource "azuredevops_agent_pool" "self_hosted" {
  count = var.self_hosted_pool_name == null ? 0 : 1

  name           = var.self_hosted_pool_name
  auto_provision = false
  auto_update    = true
}

resource "azuredevops_agent_queue" "self_hosted" {
  count = var.self_hosted_pool_name == null ? 0 : 1

  project_id    = azuredevops_project.lab.id
  agent_pool_id = azuredevops_agent_pool.self_hosted[0].id
}

resource "azuredevops_build_definition" "ci" {
  count = var.repo_seeded ? 1 : 0

  project_id      = azuredevops_project.lab.id
  name            = "fabric-lab-ci"
  path            = "\\fabric-lab"
  agent_pool_name = local.pool_name

  ci_trigger {
    use_yaml = true
  }

  repository {
    repo_type   = "TfsGit"
    repo_id     = azuredevops_git_repository.lab.id
    branch_name = local.main_ref
    yml_path    = "pipelines/ci.yml"
  }
}

resource "azuredevops_build_definition" "deploy" {
  count = var.repo_seeded ? 1 : 0

  project_id      = azuredevops_project.lab.id
  name            = "fabric-lab-deploy"
  path            = "\\fabric-lab"
  agent_pool_name = local.pool_name

  ci_trigger {
    use_yaml = true
  }

  repository {
    repo_type   = "TfsGit"
    repo_id     = azuredevops_git_repository.lab.id
    branch_name = local.main_ref
    yml_path    = "pipelines/deploy.yml"
  }
}

resource "azuredevops_build_definition" "pr" {
  count = var.repo_seeded ? 1 : 0

  project_id      = azuredevops_project.lab.id
  name            = "fabric-lab-pr"
  path            = "\\fabric-lab"
  agent_pool_name = local.pool_name

  repository {
    repo_type   = "TfsGit"
    repo_id     = azuredevops_git_repository.lab.id
    branch_name = local.main_ref
    yml_path    = "pipelines/pr.yml"
  }
}

locals {
  deploy_resources = merge(
    { for stage, endpoint in azuredevops_serviceendpoint_azurerm.stage : "endpoint-${stage}" => { type = "endpoint", id = endpoint.id } },
    { for stage, group in azuredevops_variable_group.stage : "variablegroup-${stage}" => { type = "variablegroup", id = group.id } },
    { for stage, env in azuredevops_environment.stage : "environment-${stage}" => { type = "environment", id = env.id } },
  )
  self_hosted_queue = { for queue in azuredevops_agent_queue.self_hosted : "queue" => { type = "queue", id = queue.id } }
}

resource "azuredevops_pipeline_authorization" "deploy" {
  for_each = var.repo_seeded ? merge(local.deploy_resources, local.self_hosted_queue) : {}

  project_id  = azuredevops_project.lab.id
  resource_id = each.value.id
  type        = each.value.type
  pipeline_id = azuredevops_build_definition.deploy[0].id
}

resource "azuredevops_pipeline_authorization" "ci_queue" {
  for_each = var.repo_seeded ? local.self_hosted_queue : {}

  project_id  = azuredevops_project.lab.id
  resource_id = each.value.id
  type        = each.value.type
  pipeline_id = azuredevops_build_definition.ci[0].id
}

resource "azuredevops_pipeline_authorization" "pr_queue" {
  for_each = var.repo_seeded ? local.self_hosted_queue : {}

  project_id  = azuredevops_project.lab.id
  resource_id = each.value.id
  type        = each.value.type
  pipeline_id = azuredevops_build_definition.pr[0].id
}
