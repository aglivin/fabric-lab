variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "github_pat" {
  type      = string
  sensitive = true
  default   = null
}

variable "github_repository_url" {
  type    = string
  default = "https://github.com/aglivin/fabric-lab"
}
