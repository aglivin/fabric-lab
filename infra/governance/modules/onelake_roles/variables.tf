variable "permissions" {
  description = "Rows of TR_AUTH_PERMISSIONS as returned by csvdecode."
  type        = list(map(string))

  validation {
    condition     = alltrue([for row in var.permissions : contains(["EQ", "BT", "CP"], row["Operator"])])
    error_message = "Unknown Operator in: ${join(", ", [for row in var.permissions : "${row["Permission-ID"]} (${row["Operator"]})" if !contains(["EQ", "BT", "CP"], row["Operator"])])}. Use EQ, BT or CP."
  }
}

variable "user_object_ids" {
  description = "Entra object id per User-ID; users missing here get no role."
  type        = map(string)
}

variable "restriction_group_object_ids" {
  description = "Entra object id of the gov- group per Restriction."
  type        = map(string)
}

variable "dimension_values" {
  description = "Known values per column, used to expand CP patterns into IN lists."
  type        = map(list(string))
}

variable "tenant_id" {
  type = string
}

variable "schema_name" {
  type    = string
  default = "dbo"
}

variable "base_columns" {
  description = "Columns without a KPI condition, per table. Columns in masked_columns stay hidden except for unmasked_restrictions."
  type        = map(list(string))
  default = {
    sales     = ["order_id", "order_date", "company_code", "sales_org", "sales_office", "customer_id", "material_id", "quantity_kg", "net_sales_eur"]
    sales_agg = ["order_month", "company_code", "sales_org", "sales_office", "quantity_kg", "net_sales_eur"]
  }
}

variable "masked_columns" {
  description = "Base columns hidden from every role outside unmasked_restrictions, per table."
  type        = map(list(string))
  default = {
    sales = ["customer_id"]
  }
}

variable "unmasked_restrictions" {
  description = "Restrictions whose role may read masked_columns."
  type        = list(string)
  default     = ["R_CONTROLLING_ALL"]
}

variable "kpi_columns" {
  description = "Column unlocked by a KPI row."
  type        = map(string)
  default = {
    COST_OF_SALES   = "cost_of_sales_eur"
    MATERIAL_MARGIN = "material_margin_eur"
  }
}

variable "dimension_columns" {
  description = "Column filtered by a dimension Criterion."
  type        = map(string)
  default = {
    CompanyCode = "company_code"
    SalesOrg    = "sales_org"
    SalesOffice = "sales_office"
  }
}
