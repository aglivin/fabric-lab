# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000002",
# META       "default_lakehouse_name": "lh_silver",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Silver
# Casts bronze string columns to their types, trims text, drops rows without a key and removes duplicates by key (latest ingest wins).

# CELL ********************

from pyspark.sql import Window
from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
bronze = settings.lh_bronze
silver = settings.lh_silver

spark.conf.set("spark.databricks.delta.properties.defaults.columnMapping.mode", "name")
spark.conf.set("spark.databricks.delta.properties.defaults.minReaderVersion", "2")
spark.conf.set("spark.databricks.delta.properties.defaults.minWriterVersion", "5")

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

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

def to_silver(table: str, spec: dict) -> int:
    source = spark.table(f"{bronze}.dbo.{table}")
    typed = source.select(
        *[
            F.trim(F.col(f"`{name}`")).cast(data_type).alias(name)
            for name, data_type in spec["types"].items()
        ],
        F.col("_ingested_at"),
    )
    keyed = typed.dropna(subset=spec["keys"])
    latest_first = Window.partitionBy(*[F.col(f"`{key}`") for key in spec["keys"]]).orderBy(F.col("_ingested_at").desc())
    deduplicated = (
        keyed.withColumn("_rank", F.row_number().over(latest_first))
        .filter(F.col("_rank") == 1)
        .drop("_rank")
    )
    deduplicated.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(f"{silver}.dbo.{table}")
    return spark.table(f"{silver}.dbo.{table}").count()


row_counts = {table: to_silver(table, spec) for table, spec in SCHEMAS.items()}
display(spark.createDataFrame(list(row_counts.items()), ["table", "rows"]))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
