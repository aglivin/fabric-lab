SCHEMAS = {
    "sales": {
        "keys": ["order_id"],
        "types": {
            "order_id": "string",
            "order_date": "date",
            "company_code": "string",
            "sales_org": "string",
            "sales_office": "string",
            "customer_id": "string",
            "material_id": "string",
            "quantity_kg": "decimal(18,3)",
            "net_sales_eur": "decimal(18,2)",
            "cost_of_sales_eur": "decimal(18,2)",
            "material_margin_eur": "decimal(18,2)",
        },
    },
    "TR_AUTH_PERMISSIONS": {
        "keys": ["Permission-ID"],
        "types": {
            "Permission-ID": "string",
            "User-ID": "string",
            "Restriction": "string",
            "Criterion": "string",
            "Operator": "string",
            "First Value": "string",
            "Second Values": "string",
            "Comment": "string",
        },
    },
    "TR_AUTH_PERMISSIONS_FACT_VIEW": {
        "keys": ["Usergroup", "FactView"],
        "types": {"Usergroup": "string", "FactView": "string", "Comment": "string"},
    },
    "TR_AUTH_PERMISSIONS_USER_USERGROUPS": {
        "keys": ["User", "Usergroup"],
        "types": {"User": "string", "Usergroup": "string"},
    },
    "user_directory": {
        "keys": ["user_id"],
        "types": {"user_id": "string", "upn": "string"},
    },
    "dq_domain": {
        "keys": ["domain_id"],
        "types": {"domain_id": "string", "domain_name": "string"},
    },
    "dq_data_asset": {
        "keys": ["asset_id"],
        "types": {"asset_id": "string", "asset_name": "string", "domain_id": "string"},
    },
    "dq_rule": {
        "keys": ["rule_id"],
        "types": {
            "rule_id": "string",
            "asset_id": "string",
            "rule_type": "string",
            "field": "string",
            "description": "string",
            "owner_group": "string",
        },
    },
    "dq_result": {
        "keys": ["run_date", "rule_id", "company_code"],
        "types": {
            "run_date": "date",
            "rule_id": "string",
            "company_code": "string",
            "records_checked": "bigint",
            "records_failed": "bigint",
        },
    },
    "dq_ownership": {
        "keys": ["asset_id"],
        "types": {"asset_id": "string", "owner_upn": "string", "steward_group": "string"},
    },
}
