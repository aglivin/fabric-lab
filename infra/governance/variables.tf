variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "data_dir" {
  description = "Folder with the TR_AUTH_* tables and user_directory.csv."
  type        = string
  default     = null
}

variable "dimension_values_path" {
  description = "JSON with the known values per dimension column, used to expand CP patterns."
  type        = string
  default     = null
}

variable "lakehouse_name" {
  type    = string
  default = "lh_gold"
}

variable "manage_onelake_roles" {
  description = "Create OneLake roles with Terraform. Set false when apply_roles.py or nb_05_security_sync owns the roles."
  type        = bool
  default     = true
}

variable "usergroups_with_workspace_role" {
  description = "Usergroups that infra/fabric already assigns to the workspace of each stage; skipped here to avoid a duplicate assignment."
  type        = map(list(string))
  default = {
    dev  = ["g-controlling-all", "g-dq-stewards"]
    test = ["g-controlling-all"]
    prod = ["g-controlling-all"]
  }
}
