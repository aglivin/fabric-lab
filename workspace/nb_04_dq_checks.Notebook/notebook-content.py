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

# # DQ checks
# Evaluates every `dq_rule` whose field exists in `silver.sales`, per company code, and merges the counts into `silver.dq_result` for the run date.
# Rule types: `condition` (value present), `check_table` (value in the reference list), `reusable` (format), `movement` (no negative or extreme values).

# PARAMETERS CELL ********************

run_date = ""

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import datetime
import json

from delta.tables import DeltaTable
from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
silver = settings.lh_silver
max_fail_pct = float(settings.dq_max_fail_pct)
effective_run_date = run_date or datetime.date.today().isoformat()

sales = spark.table(f"{silver}.dbo.sales")
rules = spark.table(f"{silver}.dbo.dq_rule").filter(F.col("field").isin(sales.columns)).collect()
if not rules:
    notebookutils.notebook.exit(json.dumps({"run_date": effective_run_date, "rules": 0, "fail_pct": 0.0, "threshold_pct": max_fail_pct}))
known_companies = [row.company_code for row in sales.select("company_code").distinct().collect()]

FORMATS = {
    "order_id": r"^SO[0-9]{7}$",
    "customer_id": r"^C[0-9]{5}$",
    "company_code": r"^[A-Z]{2}[0-9]{2}$",
}


def passes(rule_type: str, field: str):
    value = F.col(field)
    if rule_type == "condition":
        return value.isNotNull() & (F.trim(value.cast("string")) != "")
    if rule_type == "check_table" and field == "company_code":
        return value.isin(known_companies)
    if rule_type == "reusable" and field in FORMATS:
        return value.cast("string").rlike(FORMATS[field])
    if rule_type == "movement" and field == "net_sales_eur":
        return value.between(0, 1_000_000)
    return value.isNotNull()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

results = None
for rule in rules:
    per_company = sales.groupBy("company_code").agg(
        F.count(F.lit(1)).alias("records_checked"),
        F.sum(F.when(passes(rule.rule_type, rule.field), 0).otherwise(1)).alias("records_failed"),
    ).select(
        F.lit(effective_run_date).cast("date").alias("run_date"),
        F.lit(rule.rule_id).alias("rule_id"),
        "company_code",
        F.col("records_checked").cast("bigint"),
        F.col("records_failed").cast("bigint"),
    )
    results = per_company if results is None else results.unionByName(per_company)

target = DeltaTable.forName(spark, f"{silver}.dbo.dq_result")
(
    target.alias("t")
    .merge(
        results.withColumn("_ingested_at", F.current_timestamp()).alias("s"),
        "t.run_date = s.run_date AND t.rule_id = s.rule_id AND t.company_code = s.company_code",
    )
    .whenMatchedUpdateAll()
    .whenNotMatchedInsertAll()
    .execute()
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

summary = results.agg(F.sum("records_checked").alias("checked"), F.sum("records_failed").alias("failed")).first()
fail_pct = 100.0 * summary.failed / summary.checked if summary.checked else 0.0
outcome = {"run_date": effective_run_date, "rules": len(rules), "fail_pct": round(fail_pct, 4), "threshold_pct": max_fail_pct}
if fail_pct > max_fail_pct:
    raise ValueError(f"DQ fail rate above threshold: {json.dumps(outcome)}")
notebookutils.notebook.exit(json.dumps(outcome))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
