# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000003",
# META       "default_lakehouse_name": "lh_gold",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # OneLake security sync
# OneLake security roles are static, so this notebook rebuilds them from `TR_AUTH_PERMISSIONS`, `TR_AUTH_PERMISSIONS_USER_USERGROUPS` and `user_directory` on every run.
# Rules (same as `sec.fn_scope`): criteria inside one restriction are AND, restrictions are OR, `g-controlling-all` sees everything, a user without `user_directory` mapping or without dimension rows gets no role.
# `KPI` rows become column constraints. `customer_id` stays hidden from every role except `g-controlling-all`. `BT` ranges and `CP` patterns are expanded to the current values in `sales` (OneLake rejects `>=`/`<=` on strings). The PUT replaces all roles of `lh_gold`; the current `DefaultReader` is read first and sent again. An empty role list aborts the run before any PUT.

# PARAMETERS CELL ********************

dry_run = True

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
import re
from collections import defaultdict

import requests

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
gold = settings.lh_gold
tenant_id = settings.tenant_id
workspace_id = notebookutils.runtime.context["currentWorkspaceId"]
lakehouse_id = notebookutils.lakehouse.get(gold).id

FABRIC_API = "https://api.fabric.microsoft.com/v1"
GRAPH_API = "https://graph.microsoft.com/v1.0"
BYPASS_GROUP = "g-controlling-all"
DIMENSIONS = {"CompanyCode": "company_code", "SalesOrg": "sales_org", "SalesOffice": "sales_office"}
BASE_COLUMNS = {
    "sales": ["order_id", "order_date", "company_code", "sales_org", "sales_office", "material_id", "quantity_kg", "net_sales_eur"],
    "sales_agg": ["order_month", "company_code", "sales_org", "sales_office", "quantity_kg", "net_sales_eur"],
}
KPI_COLUMNS = {"COST_OF_SALES": "cost_of_sales_eur", "MATERIAL_MARGIN": "material_margin_eur"}
SCOPED_TABLES = list(BASE_COLUMNS)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

permissions = [row.asDict() for row in spark.table(f"{gold}.dbo.TR_AUTH_PERMISSIONS").collect()]
memberships = [row.asDict() for row in spark.table(f"{gold}.dbo.TR_AUTH_PERMISSIONS_USER_USERGROUPS").collect()]
upn_by_user = {row.user_id: row.upn for row in spark.table(f"{gold}.dbo.user_directory").collect()}
dimension_values = {
    column: sorted(row[0] for row in spark.table(f"{gold}.dbo.sales").select(column).distinct().collect())
    for column in DIMENSIONS.values()
}

bypass_users = {row["User"] for row in memberships if row["Usergroup"] == BYPASS_GROUP}
restrictions = defaultdict(lambda: defaultdict(list))
kpis_by_user = defaultdict(set)
for row in permissions:
    if row["Criterion"] in DIMENSIONS:
        restrictions[row["User-ID"]][row["Restriction"]].append(row)
    elif row["Criterion"] == "KPI" and row["Operator"] == "EQ":
        kpis_by_user[row["User-ID"]].add(row["First Value"])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

def star_pattern(pattern: str) -> re.Pattern:
    return re.compile("".join(".*" if char == "*" else re.escape(char) for char in pattern), re.S)


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def value_condition(column: str, row: dict) -> str:
    if row["Operator"] == "EQ":
        return f"{column} = {quote(row['First Value'])}"
    if row["Operator"] == "BT":
        matches = [value for value in dimension_values[column] if row["First Value"] <= value <= row["Second Values"]]
    elif row["Operator"] == "CP":
        matches = [value for value in dimension_values[column] if star_pattern(row["First Value"]).fullmatch(value)]
    else:
        raise ValueError(f"Unknown operator {row['Operator']} in {row['Permission-ID']}")
    if not matches:
        return f"({column} IS NULL AND {column} IS NOT NULL)"
    return f"{column} IN ({', '.join(quote(value) for value in matches)})"


def restriction_condition(rows: list) -> str:
    by_criterion = defaultdict(list)
    for row in rows:
        by_criterion[row["Criterion"]].append(row)
    parts = [
        "(" + " OR ".join(value_condition(DIMENSIONS[criterion], row) for row in criterion_rows) + ")"
        for criterion, criterion_rows in sorted(by_criterion.items())
    ]
    return "(" + " AND ".join(parts) + ")"


def user_predicate(user_id: str) -> str:
    return " OR ".join(restriction_condition(rows) for _, rows in sorted(restrictions[user_id].items()))


def allowed_columns(user_id: str, table: str) -> list:
    extra = [column for kpi, column in KPI_COLUMNS.items() if kpi in kpis_by_user[user_id]]
    return BASE_COLUMNS[table] + extra

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

graph_token = None if dry_run else notebookutils.credentials.getToken("https://graph.microsoft.com")


def object_id(upn: str) -> str:
    if dry_run:
        return upn
    response = requests.get(
        f"{GRAPH_API}/users/{upn}?$select=id",
        headers={"Authorization": f"Bearer {graph_token}"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["id"]


def path_rule(constraints: dict) -> dict:
    rule = {
        "effect": "Permit",
        "permission": [
            {"attributeName": "Path", "attributeValueIncludedIn": [f"/Tables/dbo/{table}" for table in SCOPED_TABLES]},
            {"attributeName": "Action", "attributeValueIncludedIn": ["Read"]},
        ],
    }
    if constraints:
        rule["constraints"] = constraints
    return rule


def entra_members(user_ids) -> dict:
    return {
        "microsoftEntraMembers": [
            {"tenantId": tenant_id, "objectId": object_id(upn_by_user[user_id])} for user_id in sorted(user_ids)
        ]
    }


mapped_bypass = {user_id for user_id in bypass_users if user_id in upn_by_user}
roles = []
if mapped_bypass:
    roles.append({"name": "ScopeControllingAll", "decisionRules": [path_rule({})], "members": entra_members(mapped_bypass)})

skipped = []
for user_id in sorted(set(restrictions) - bypass_users):
    if user_id not in upn_by_user:
        skipped.append(user_id)
        continue
    predicate = user_predicate(user_id)
    constraints = {
        "rows": [
            {"tablePath": f"/Tables/dbo/{table}", "value": f"SELECT * FROM dbo.{table} WHERE {predicate}"}
            for table in SCOPED_TABLES
        ],
        "columns": [
            {
                "tablePath": f"/Tables/dbo/{table}",
                "columnNames": allowed_columns(user_id, table),
                "columnEffect": "Permit",
                "columnAction": ["Read"],
            }
            for table in SCOPED_TABLES
        ],
    }
    roles.append({"name": f"Scope{user_id}", "decisionRules": [path_rule(constraints)], "members": entra_members([user_id])})

if not roles:
    raise RuntimeError("No roles computed, refusing to replace OneLake security roles")

print(json.dumps({"roles": len(roles), "skipped_unmapped": skipped}, indent=2))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

if dry_run:
    notebookutils.notebook.exit(json.dumps({"status": "computed only", "roles": len(roles), "dry_run": True}))

fabric_token = notebookutils.credentials.getToken("pbi")
roles_url = f"{FABRIC_API}/workspaces/{workspace_id}/items/{lakehouse_id}/dataAccessRoles"
auth_headers = {"Authorization": f"Bearer {fabric_token}"}
current = requests.get(roles_url, headers=auth_headers, timeout=60)
current.raise_for_status()
default_reader = [role for role in current.json().get("value", []) if role.get("name") == "DefaultReader"]
payload_roles = default_reader + roles
response = requests.put(
    roles_url,
    headers={"Authorization": f"Bearer {fabric_token}", "Content-Type": "application/json"},
    data=json.dumps({"value": payload_roles}),
    timeout=60,
)
response.raise_for_status()
notebookutils.notebook.exit(json.dumps({"status": response.status_code, "roles": len(payload_roles), "dry_run": False}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
