import csv
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "sources"))

from notebook_cells import notebook_cells

SILVER = "nb_02_silver.Notebook"
GOLD = "nb_03_gold.Notebook"
SETTINGS = SimpleNamespace(lh_bronze="lh_bronze", lh_silver="lh_silver", lh_gold="lh_gold")
NOTEBOOK_ONLY_COLUMNS = {"dq_kpi": {"run_month"}}
ROW_LIMIT = 40


class FakeSpark:
    def __init__(self, session, tables):
        self.session = session
        self.tables = tables
        self.conf = SimpleNamespace(set=lambda *_: None, unset=lambda *_: None)

    def table(self, name):
        return self.tables[name]

    def sql(self, _):
        return None

    def createDataFrame(self, *args):
        return self.session.createDataFrame(*args)


def bronze_rows(table, keys):
    with (ROOT / "data" / f"{table}.csv").open(encoding="utf-8", newline="") as file:
        rows = [row for _, row in zip(range(ROW_LIMIT), csv.DictReader(file), strict=False)]
    stale = [{**row, "_ingested_at": "2026-01-01"} for row in rows]
    fresh = [{**{name: f"  {value} " for name, value in row.items()}, "_ingested_at": "2026-01-02"} for row in rows[::2]]
    keyless = [{**rows[0], keys[0]: None, "_ingested_at": "2026-01-03"}]
    return stale + fresh + keyless


def bronze_tables(spark, schemas):
    tables = {}
    for table, spec in schemas.items():
        rows = bronze_rows(table, spec["keys"])
        columns = list(rows[0])
        schema = ", ".join(f"`{column}` string" for column in columns)
        tables[f"lh_bronze.dbo.{table}"] = spark.createDataFrame([tuple(row[column] for column in columns) for row in rows], schema)
    return tables


def run_notebook(name, session, tables, monkeypatch):
    from pyspark.sql.readwriter import DataFrameWriter

    monkeypatch.setattr(DataFrameWriter, "saveAsTable", lambda writer, table, *_, **__: tables.__setitem__(table, writer._df))
    utils = SimpleNamespace(
        variableLibrary=SimpleNamespace(getLibrary=lambda _: SETTINGS),
        notebook=SimpleNamespace(exit=lambda _: None),
    )
    namespace = {"spark": FakeSpark(session, tables), "notebookutils": utils, "display": lambda _: None}
    for index, cell in enumerate(cell for cell in notebook_cells(name) if not cell.startswith("# MAGIC")):
        exec(compile(cell, f"{name}:{index}", "exec"), namespace)  # noqa: S102
    return namespace


def contents(frame):
    def comparable(value):
        return round(value, 9) if isinstance(value, float) and math.isfinite(value) else value

    columns = sorted(frame.columns)
    return sorted(repr([(column, comparable(row[column])) for column in columns]) for row in frame.collect())


@pytest.fixture(scope="module")
def notebooks(spark):
    from fabriclab_lib import schemas

    with pytest.MonkeyPatch.context() as monkeypatch:
        tables = bronze_tables(spark, schemas.SCHEMAS)
        namespace = run_notebook(SILVER, spark, tables, monkeypatch)
        run_notebook(GOLD, spark, tables, monkeypatch)
    return SimpleNamespace(tables=tables, schemas=namespace["SCHEMAS"])


def test_silver_notebook_uses_the_library_schemas(notebooks):
    from fabriclab_lib import schemas

    assert notebooks.schemas == schemas.SCHEMAS


def test_silver_notebook_writes_the_library_result(notebooks):
    from fabriclab_lib import schemas, silver

    for table, spec in schemas.SCHEMAS.items():
        written = notebooks.tables[f"lh_silver.dbo.{table}"]
        expected = silver.to_silver(notebooks.tables[f"lh_bronze.dbo.{table}"], spec)
        assert written.dtypes == expected.dtypes, table
        assert contents(written) == contents(expected), table
        assert written.count() == ROW_LIMIT or table != "sales"


@pytest.mark.parametrize("table", ["sales_agg", "dq_kpi"])
def test_gold_notebook_writes_the_library_result(notebooks, table):
    from fabriclab_lib import gold

    silver = {name: notebooks.tables[f"lh_silver.dbo.{name}"].drop("_ingested_at") for name in ("sales", "dq_result", "dq_rule")}
    expected = {"sales_agg": lambda: gold.sales_agg(silver["sales"]), "dq_kpi": lambda: gold.dq_kpi(silver["dq_result"], silver["dq_rule"])}[table]()
    written = notebooks.tables[f"lh_gold.dbo.{table}"]
    assert set(written.columns) - set(expected.columns) == NOTEBOOK_ONLY_COLUMNS.get(table, set())
    comparable = written.select(*expected.columns)
    assert comparable.dtypes == expected.dtypes
    assert contents(comparable) == contents(expected)
    assert expected.count() > 0
