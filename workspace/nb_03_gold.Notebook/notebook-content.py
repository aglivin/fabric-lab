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

# # Gold
# Builds `sales` (one row per order), `sales_agg` (one row per month, company code, sales org, sales office) and `dq_kpi` (one row per run date, company code, rule type).
# Copies the authorization and DQ reference tables, creates a materialized lake view and runs `OPTIMIZE ... VORDER`.

# CELL ********************

from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
silver = settings.lh_silver
gold = settings.lh_gold

spark.conf.set("spark.sql.parquet.vorder.default", "true")
spark.conf.set("spark.databricks.delta.properties.defaults.columnMapping.mode", "name")
spark.conf.set("spark.databricks.delta.properties.defaults.minReaderVersion", "2")
spark.conf.set("spark.databricks.delta.properties.defaults.minWriterVersion", "5")


COLUMN_MAPPING_CONFS = [
    "spark.databricks.delta.properties.defaults.columnMapping.mode",
    "spark.databricks.delta.properties.defaults.minReaderVersion",
    "spark.databricks.delta.properties.defaults.minWriterVersion",
]

spark.sql(f"DROP MATERIALIZED LAKE VIEW IF EXISTS {gold}.dbo.mlv_sales_by_company")


def write_gold(frame, table: str) -> None:
    spark.sql(f"DROP TABLE IF EXISTS {gold}.dbo.{table}")
    frame.write.mode("overwrite").saveAsTable(f"{gold}.dbo.{table}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

sales = spark.table(f"{silver}.dbo.sales").drop("_ingested_at").withColumn("order_month", F.trunc("order_date", "month"))
write_gold(sales, "sales")

sales_agg = (
    sales.groupBy("order_month", "company_code", "sales_org", "sales_office")
    .agg(
        F.sum("quantity_kg").alias("quantity_kg"),
        F.sum("net_sales_eur").alias("net_sales_eur"),
        F.sum("cost_of_sales_eur").alias("cost_of_sales_eur"),
        F.sum("material_margin_eur").alias("material_margin_eur"),
    )
)
write_gold(sales_agg, "sales_agg")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

dq_result = spark.table(f"{silver}.dbo.dq_result").drop("_ingested_at")
dq_rule = spark.table(f"{silver}.dbo.dq_rule").drop("_ingested_at")
dq_kpi = (
    dq_result.join(dq_rule.select("rule_id", "rule_type"), "rule_id", "left")
    .groupBy("run_date", "company_code", "rule_type")
    .agg(F.sum("records_checked").alias("records_checked"), F.sum("records_failed").alias("records_failed"))
    .withColumn(
        "pass_rate",
        F.when(F.col("records_checked") > 0, 1 - F.col("records_failed") / F.col("records_checked")).cast("decimal(9,6)"),
    )
    .withColumn("run_month", F.trunc("run_date", "month"))
)
write_gold(dq_result, "dq_result")
write_gold(dq_kpi, "dq_kpi")

for table in [
    "dq_rule",
    "dq_domain",
    "dq_data_asset",
    "dq_ownership",
    "TR_AUTH_PERMISSIONS",
    "TR_AUTH_PERMISSIONS_FACT_VIEW",
    "TR_AUTH_PERMISSIONS_USER_USERGROUPS",
    "user_directory",
]:
    write_gold(spark.table(f"{silver}.dbo.{table}").drop("_ingested_at"), table)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

for conf in COLUMN_MAPPING_CONFS:
    spark.conf.unset(conf)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# MAGIC %%sql
# MAGIC CREATE MATERIALIZED LAKE VIEW IF NOT EXISTS lh_gold.dbo.mlv_sales_by_company
# MAGIC (
# MAGIC     CONSTRAINT non_negative_sales CHECK (net_sales_eur >= 0) ON MISMATCH DROP
# MAGIC )
# MAGIC AS
# MAGIC SELECT company_code,
# MAGIC        order_month,
# MAGIC        SUM(net_sales_eur) AS net_sales_eur,
# MAGIC        SUM(material_margin_eur) AS material_margin_eur
# MAGIC FROM lh_gold.dbo.sales_agg
# MAGIC GROUP BY company_code, order_month;

# METADATA ********************

# META {
# META   "language": "sparksql",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

for table in ["sales", "sales_agg", "dq_kpi"]:
    spark.sql(f"OPTIMIZE {gold}.dbo.{table} VORDER")

counts = {table: spark.table(f"{gold}.dbo.{table}").count() for table in ["sales", "sales_agg", "dq_kpi"]}
notebookutils.notebook.exit(str(counts))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
