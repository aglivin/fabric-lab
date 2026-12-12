from pyspark.sql import DataFrame
from pyspark.sql import functions as F

SALES_AGG_KEYS = ["order_month", "company_code", "sales_org", "sales_office"]
SALES_MEASURES = ["quantity_kg", "net_sales_eur", "cost_of_sales_eur", "material_margin_eur"]
DQ_KPI_KEYS = ["run_date", "company_code", "rule_type"]


def sales_agg(sales: DataFrame) -> DataFrame:
    return (
        sales.withColumn("order_month", F.trunc("order_date", "month"))
        .groupBy(*SALES_AGG_KEYS)
        .agg(*[F.sum(measure).alias(measure) for measure in SALES_MEASURES])
    )


def dq_kpi(dq_result: DataFrame, dq_rule: DataFrame) -> DataFrame:
    return (
        dq_result.join(dq_rule.select("rule_id", "rule_type"), "rule_id", "left")
        .groupBy(*DQ_KPI_KEYS)
        .agg(F.sum("records_checked").alias("records_checked"), F.sum("records_failed").alias("records_failed"))
        .withColumn(
            "pass_rate",
            F.when(
                F.col("records_checked") > 0, 1 - F.col("records_failed") / F.col("records_checked")
            ).cast("decimal(9,6)"),
        )
    )
