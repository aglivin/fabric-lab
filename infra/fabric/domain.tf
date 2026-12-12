data "fabric_capacity" "trial" {
  display_name = var.capacity_display_name
}

resource "fabric_domain" "sales_quality" {
  display_name = "Sales & Quality"
  description  = "Fabric Lab sales and data quality"
}

resource "fabric_domain_workspace_assignments" "sales_quality" {
  domain_id     = fabric_domain.sales_quality.id
  workspace_ids = [for workspace in fabric_workspace.lab : workspace.id]
}
