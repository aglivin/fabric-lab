variable "subscription_id" {
  type = string
}

variable "tenant_id" {
  type    = string
  default = "6f6343d0-358e-4001-990f-296c3a8f588c"
}

variable "location" {
  type    = string
  default = "germanywestcentral"
}

variable "sql_location" {
  type    = string
  default = "swedencentral"
}

variable "allowed_locations" {
  type    = list(string)
  default = ["germanywestcentral", "westeurope", "swedencentral"]
}

variable "budget_amount" {
  type    = number
  default = 5
}

variable "budget_start_date" {
  type    = string
  default = "2026-12-01T00:00:00Z"
}

variable "budget_contact_email" {
  type        = string
  description = "E-mail that receives budget alerts, set in terraform.tfvars"
}

variable "sql_admin_login" {
  type        = string
  description = "Lab admin UPN, set in terraform.tfvars"
}

variable "fabric_stage" {
  type    = string
  default = "dev"
}

variable "sales_csv_path" {
  type    = string
  default = "../../data/sales.csv"
}
