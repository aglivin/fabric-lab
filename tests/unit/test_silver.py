import datetime
from decimal import Decimal

import pytest

pytest.importorskip("pyspark")
chispa = pytest.importorskip("chispa")

from fabriclab_lib.schemas import SCHEMAS
from fabriclab_lib.silver import cast_types, deduplicate_latest, drop_null_keys, to_silver
from pyspark.sql import types as T

T1 = datetime.datetime(2026, 1, 1, 8, 0)
T2 = datetime.datetime(2026, 1, 2, 8, 0)

BRONZE_SALES_COLUMNS = list(SCHEMAS["sales"]["types"]) + ["_ingested_at"]


def bronze(spark, rows, columns):
    schema = T.StructType(
        [T.StructField(name, T.TimestampType() if name == "_ingested_at" else T.StringType()) for name in columns]
    )
    return spark.createDataFrame(rows, schema)


def sales_row(order_id, net_sales, ingested_at, company_code=" AT01 "):
    return (order_id, "2026-01-15", company_code, "AT10", "AT101", "C00001", "M001", "1.5", net_sales, "1", "0.5", ingested_at)


def test_cast_types_trims_and_casts(spark):
    frame = bronze(spark, [sales_row("SO0000001", " 12.345 ", T1)], BRONZE_SALES_COLUMNS)
    row = cast_types(frame, SCHEMAS["sales"]["types"]).first()
    assert row.company_code == "AT01"
    assert row.order_date == datetime.date(2026, 1, 15)
    assert row.net_sales_eur == Decimal("12.35")
    assert row.quantity_kg == Decimal("1.500")


def test_cast_types_keeps_column_order_and_ingest_column(spark):
    frame = bronze(spark, [sales_row("SO0000001", "1", T1)], BRONZE_SALES_COLUMNS)
    assert cast_types(frame, SCHEMAS["sales"]["types"]).columns == BRONZE_SALES_COLUMNS


def test_cast_types_handles_column_names_with_spaces_and_dashes(spark):
    columns = list(SCHEMAS["TR_AUTH_PERMISSIONS"]["types"]) + ["_ingested_at"]
    frame = bronze(spark, [("P01", "USR0001", "R1", "CompanyCode", "BT", " AT01", "AT09 ", None, T1)], columns)
    row = cast_types(frame, SCHEMAS["TR_AUTH_PERMISSIONS"]["types"]).first()
    assert (row["First Value"], row["Second Values"]) == ("AT01", "AT09")


@pytest.fixture
def ansi(spark, request):
    previous = spark.conf.get("spark.sql.ansi.enabled")
    spark.conf.set("spark.sql.ansi.enabled", request.param)
    yield request.param
    spark.conf.set("spark.sql.ansi.enabled", previous)


@pytest.mark.parametrize("ansi", ["false"], indirect=True)
def test_unparseable_value_becomes_null_on_fabric_runtime_1_3(spark, ansi):
    frame = bronze(spark, [sales_row("SO0000001", "not-a-number", T1)], BRONZE_SALES_COLUMNS)
    assert cast_types(frame, SCHEMAS["sales"]["types"]).first().net_sales_eur is None


@pytest.mark.parametrize("ansi", ["true"], indirect=True)
def test_unparseable_value_fails_the_job_under_ansi_mode(spark, ansi):
    from pyspark.errors import PySparkException
    from py4j.protocol import Py4JJavaError

    frame = bronze(spark, [sales_row("SO0000001", "not-a-number", T1)], BRONZE_SALES_COLUMNS)
    with pytest.raises((PySparkException, Py4JJavaError)):
        cast_types(frame, SCHEMAS["sales"]["types"]).collect()


def test_drop_null_keys(spark):
    frame = spark.createDataFrame([("a", 1), (None, 2)], "order_id string, v int")
    expected = spark.createDataFrame([("a", 1)], "order_id string, v int")
    chispa.assert_df_equality(drop_null_keys(frame, ["order_id"]), expected)


def test_deduplicate_latest_keeps_latest_ingest(spark):
    frame = spark.createDataFrame(
        [("SO1", "old", T1), ("SO1", "new", T2), ("SO2", "only", T1)],
        "order_id string, v string, _ingested_at timestamp",
    )
    expected = spark.createDataFrame(
        [("SO1", "new", T2), ("SO2", "only", T1)], "order_id string, v string, _ingested_at timestamp"
    )
    chispa.assert_df_equality(deduplicate_latest(frame, ["order_id"]), expected, ignore_row_order=True)


def test_deduplicate_latest_with_composite_key(spark):
    frame = spark.createDataFrame(
        [("U1", "g-a", T1), ("U1", "g-a", T2), ("U1", "g-b", T1)],
        "User string, Usergroup string, _ingested_at timestamp",
    )
    assert deduplicate_latest(frame, ["User", "Usergroup"]).count() == 2


def test_to_silver_end_to_end(spark):
    frame = bronze(
        spark,
        [sales_row("SO0000001", "1", T1), sales_row("SO0000001", "2", T2), sales_row(None, "3", T2)],
        BRONZE_SALES_COLUMNS,
    )
    result = to_silver(frame, SCHEMAS["sales"]).collect()
    assert [(row.order_id, row.net_sales_eur) for row in result] == [("SO0000001", Decimal("2.00"))]


@pytest.mark.parametrize("table", sorted(SCHEMAS))
def test_every_schema_declares_its_keys_as_columns(table):
    spec = SCHEMAS[table]
    assert spec["keys"] and set(spec["keys"]) <= set(spec["types"])
