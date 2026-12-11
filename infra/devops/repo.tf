resource "azuredevops_project" "lab" {
  name               = var.project_name
  visibility         = "private"
  version_control    = "Git"
  work_item_template = "Agile"
  description        = "Fabric lab: mirror of GitHub aglivin/fabric-lab, ADO pipelines, Fabric Git integration"
}

resource "azuredevops_git_repository" "lab" {
  project_id = azuredevops_project.lab.id
  name       = var.repo_name

  initialization {
    init_type = "Uninitialized"
  }

  lifecycle {
    ignore_changes = [initialization]
  }
}

resource "azuredevops_git_permissions" "owner_bypass" {
  project_id    = azuredevops_project.lab.id
  repository_id = azuredevops_git_repository.lab.id
  principal     = local.owner.descriptor
  permissions = {
    PolicyExempt            = "Allow"
    PullRequestBypassPolicy = "Allow"
  }
}

resource "azuredevops_branch_policy_min_reviewers" "main" {
  count = var.repo_seeded && var.min_reviewers > 0 ? 1 : 0

  project_id = azuredevops_project.lab.id
  enabled    = true
  blocking   = true

  settings {
    reviewer_count     = var.min_reviewers
    submitter_can_vote = true

    scope {
      repository_id  = azuredevops_git_repository.lab.id
      repository_ref = local.main_ref
      match_type     = "Exact"
    }
  }
}

resource "azuredevops_branch_policy_build_validation" "main_pr" {
  count = var.repo_seeded ? 1 : 0

  project_id = azuredevops_project.lab.id
  enabled    = true
  blocking   = true

  settings {
    display_name        = "PR validation"
    build_definition_id = azuredevops_build_definition.pr[0].id
    valid_duration      = 720

    scope {
      repository_id  = azuredevops_git_repository.lab.id
      repository_ref = local.main_ref
      match_type     = "Exact"
    }
  }
}

data "azuredevops_group" "contributors" {
  project_id = azuredevops_project.lab.id
  name       = "Contributors"
}

resource "azuredevops_service_principal_entitlement" "mirror" {
  origin_id            = local.cicd_object_id
  origin               = "aad"
  account_license_type = "express"
}

resource "azuredevops_group_membership" "mirror_contributor" {
  group   = data.azuredevops_group.contributors.descriptor
  members = [azuredevops_service_principal_entitlement.mirror.descriptor]
  mode    = "add"
}

resource "azuredevops_git_permissions" "mirror_push" {
  project_id    = azuredevops_project.lab.id
  repository_id = azuredevops_git_repository.lab.id
  principal     = azuredevops_service_principal_entitlement.mirror.descriptor
  permissions = {
    GenericRead       = "Allow"
    GenericContribute = "Allow"
    PolicyExempt      = "Allow"
  }
}
