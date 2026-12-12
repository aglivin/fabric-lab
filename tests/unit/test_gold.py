import datetime
from decimal import Decimal

import pytest

pytest.importorskip("pyspark")
chispa = pytest.importorskip("chispa")

from fabriclab_lib.gold import dq_kpi, sales_agg

SALES_SCHEMA = (
    "order_id string, order_date date, company_code string, sales_org string, sales_office string, "
    "quantity_kg decimal(18,3), net_sales_eur decimal(18,2), cost_of_sales_eur decimal(18,2), "
    "material_margin_eur decimal(18,2)"
)
JAN_5 = datetime.date(2026, 1, 5)
JAN_28 = datetime.date(2026, 1, 28)
FEB_1 = datetime.date(2026, 2, 1)
D = Decimal


def sale(order_id, order_date, office, net):
    return (order_id, order_date, "AT01", "AT10", office, D("1.000"), D(net), D("1.00"), D(net) - D("1.00"))


def test_sales_agg_groups_by_month_and_org_units(spark):
    sales = spark.createDataFrame(
        [sale("SO1", JAN_5, "AT101", "10.00"), sale("SO2", JAN_28, "AT101", "5.00"), sale("SO3", FEB_1, "AT101", "7.00"),
         sale("SO4", JAN_5, "AT102", "3.00")],
        SALES_SCHEMA,
    )
    result = {
        (row.order_month, row.sales_office): (row.net_sales_eur, row.quantity_kg, row.material_margin_eur)
        for row in sales_agg(sales).collect()
    }
    assert result == {
        (datetime.date(2026, 1, 1), "AT101"): (D("15.00"), D("2.000"), D("13.00")),
        (datetime.date(2026, 2, 1), "AT101"): (D("7.00"), D("1.000"), D("6.00")),
        (datetime.date(2026, 1, 1), "AT102"): (D("3.00"), D("1.000"), D("2.00")),
    }


def test_sales_agg_preserves_totals(spark):
    sales = spark.createDataFrame([sale(f"SO{i}", JAN_5, f"AT10{i % 3}", f"{i}.25") for i in range(1, 20)], SALES_SCHEMA)
    total = sum(row.net_sales_eur for row in sales.collect())
    assert sum(row.net_sales_eur for row in sales_agg(sales).collect()) == total


def test_sales_agg_columns(spark):
    sales = spark.createDataFrame([sale("SO1", JAN_5, "AT101", "1.00")], SALES_SCHEMA)
    assert sales_agg(sales).columns == [
        "order_month", "company_code", "sales_org", "sales_office",
        "quantity_kg", "net_sales_eur", "cost_of_sales_eur", "material_margin_eur",
    ]


def test_dq_kpi_pass_rate_and_unknown_rule(spark):
    results = spark.createDataFrame(
        [(JAN_5, "R1", "AT01", 100, 10), (JAN_5, "R2", "AT01", 100, 0), (JAN_5, "R9", "AT01", 50, 5),
         (JAN_5, "R1", "DE01", 0, 0)],
        "run_date date, rule_id string, company_code string, records_checked bigint, records_failed bigint",
    )
    rules = spark.createDataFrame([("R1", "condition"), ("R2", "condition")], "rule_id string, rule_type string")
    expected = spark.createDataFrame(
        [(JAN_5, "AT01", "condition", 200, 10, D("0.950000")),
         (JAN_5, "AT01", None, 50, 5, D("0.900000")),
         (JAN_5, "DE01", "condition", 0, 0, None)],
        "run_date date, company_code string, rule_type string, records_checked bigint, records_failed bigint, "
        "pass_rate decimal(9,6)",
    )
    chispa.assert_df_equality(
        dq_kpi(results, rules), expected, ignore_row_order=True, ignore_nullable=True
    )
