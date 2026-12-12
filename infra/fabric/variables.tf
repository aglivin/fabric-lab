variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "capacity_display_name" {
  type = string
}

variable "stages" {
  type    = list(string)
  default = ["dev", "test", "prod"]
}

variable "workspace_prefix" {
  type    = string
  default = "ws-fabriclab"
}
