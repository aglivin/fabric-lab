# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000001",
# META       "default_lakehouse_name": "lh_bronze",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Bronze ingest
# Reads every CSV from `Files/landing` of `lh_bronze` and writes it as a Delta table in `lh_bronze.dbo`, with load metadata.

# PARAMETERS CELL ********************

run_id = "manual"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
landing_path = settings.landing_path
bronze = settings.lh_bronze

spark.conf.set("spark.databricks.delta.properties.defaults.columnMapping.mode", "name")
spark.conf.set("spark.databricks.delta.properties.defaults.minReaderVersion", "2")
spark.conf.set("spark.databricks.delta.properties.defaults.minWriterVersion", "5")

SOURCE_TABLES = [
    "sales",
    "TR_AUTH_PERMISSIONS",
    "TR_AUTH_PERMISSIONS_FACT_VIEW",
    "TR_AUTH_PERMISSIONS_USER_USERGROUPS",
    "user_directory",
    "dq_domain",
    "dq_data_asset",
    "dq_rule",
    "dq_result",
    "dq_ownership",
]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

def ingest(table: str) -> int:
    frame = (
        spark.read.option("header", True)
        .option("inferSchema", False)
        .csv(f"{landing_path}/{table}.csv")
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_source_file", F.input_file_name())
        .withColumn("_run_id", F.lit(run_id))
    )
    frame.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(f"{bronze}.dbo.{table}")
    return spark.table(f"{bronze}.dbo.{table}").count()


row_counts = {table: ingest(table) for table in SOURCE_TABLES}
display(spark.createDataFrame(list(row_counts.items()), ["table", "rows"]))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json

notebookutils.notebook.exit(json.dumps(row_counts))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
