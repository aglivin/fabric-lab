variable "ado_org_name" {
  type = string
}

variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "project_name" {
  type    = string
  default = "fabric-lab"
}

variable "repo_name" {
  type    = string
  default = "fabric-lab"
}

variable "owner_upn" {
  type        = string
  description = "Lab admin UPN, set in terraform.tfvars"
}

variable "repo_seeded" {
  type    = bool
  default = false
}

variable "min_reviewers" {
  type    = number
  default = 0
}

variable "self_hosted_pool_name" {
  type     = string
  default  = null
  nullable = true
}

variable "fabric_git_branch" {
  type        = string
  description = "Branch with only the items that Fabric Git integration can create, written by ops/git_sync_branch.sh"
  default     = "fabric-git-sync"
}

variable "fabric_git_directory" {
  type    = string
  default = "/workspace"
}
