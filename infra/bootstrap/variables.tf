variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "users_csv_path" {
  type     = string
  default  = null
  nullable = true
}

variable "github_repo" {
  type    = string
  default = "aglivin/fabric-lab"
}

variable "power_bi_delegated_scopes" {
  type = list(string)
  default = [
    "Capacity.ReadWrite.All",
    "Workspace.ReadWrite.All",
    "Item.ReadWrite.All",
    "Item.Execute.All",
    "Tenant.ReadWrite.All",
  ]
}

variable "github_repo_immutable" {
  type        = string
  description = "GitHub OIDC subject repo part with immutable ids, owner@ownerId/repo@repoId"
  default     = "aglivin@157980192/fabric-lab@1493107688"
}
