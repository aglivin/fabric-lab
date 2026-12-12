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

# # Integration tests
# Runs inside Fabric, from the UI (Run all) or from a pipeline / `ops/run_item.py notebook nb_90_tests --workspace ws-fabriclab-test`.
# 1. Optionally runs `nb_01 → nb_02 → nb_04 → nb_03` with `notebookutils.notebook.runMultiple` (same order as `pl_daily`).
# 2. Checks row counts, schemas, keys and reconciliation between `lh_silver` and `lh_gold`.
# 3. Checks RLS expectations on the authorization tables; with `fabriclab_lib` attached through Environment `env_spark` it also evaluates the scope predicate per persona.
# 4. Evaluates DAX measures of `sm_sales` with semantic link (`sempy`) and compares them with Spark totals.
# 5. Appends every result to `lh_gold.tests.test_results` and returns a JSON summary as exit value. With `fail_on_error = True` a failed check fails the run, so the pipeline activity or the CI job fails too.

# PARAMETERS CELL ********************

run_pipeline = False
test_semantic_model = True
persist_results = True
fail_on_error = True
pipeline_timeout_seconds = 7200
semantic_model = "sm_sales"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import datetime
import json
import time
from decimal import Decimal

from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")
silver = settings.lh_silver
gold = settings.lh_gold
run_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
results = []


class Skip(Exception):
    pass


def check(name):
    def register(test):
        started = time.time()
        try:
            detail, outcome = test(), "passed"
        except Skip as reason:
            detail, outcome = str(reason), "skipped"
        except AssertionError as error:
            detail, outcome = str(error), "failed"
        except Exception as error:
            detail, outcome = f"{type(error).__name__}: {error}", "error"
        results.append(
            {
                "name": name,
                "outcome": outcome,
                "detail": "" if detail is None else str(detail)[:2000],
                "seconds": round(time.time() - started, 2),
            }
        )
        print(f"{outcome.upper():8} {name} {'' if detail is None else detail}")
        return test

    return register


def table(lakehouse, name):
    return spark.table(f"{lakehouse}.dbo.{name}")


def total(frame, column):
    return frame.agg(F.sum(column).alias("total")).first()["total"] or Decimal(0)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## 1. Run the medallion notebooks
# `runMultiple` takes a DAG: every activity names a notebook, its arguments and dependencies. Off by default, so a UI run only checks the current data.

# CELL ********************

PIPELINE = ["nb_01_bronze_ingest", "nb_02_silver", "nb_04_dq_checks", "nb_03_gold"]

if run_pipeline:

    @check("pipeline nb_01 → nb_02 → nb_04 → nb_03 completes")
    def run_medallion():
        dag = {
            "activities": [
                {
                    "name": name,
                    "path": name,
                    "timeoutPerCellInSeconds": 1800,
                    "args": {},
                    "dependencies": PIPELINE[index - 1 : index] if index else [],
                }
                for index, name in enumerate(PIPELINE)
            ],
            "timeoutInSeconds": pipeline_timeout_seconds,
            "concurrency": 1,
        }
        run = notebookutils.notebook.runMultiple(dag)
        failed = {name: str(outcome.get("exception")) for name, outcome in run.items() if outcome.get("exception")}
        assert not failed, failed
        return {name: outcome.get("exitVal") for name, outcome in run.items()}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## 2. Data checks: counts, schema, keys, reconciliation

# CELL ********************

GOLD_SCHEMAS = {
    "sales": {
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
        "order_month": "date",
    },
    "dq_kpi": {
        "run_date": "date",
        "run_month": "date",
        "company_code": "string",
        "rule_type": "string",
        "records_checked": "bigint",
        "records_failed": "bigint",
        "pass_rate": "decimal(9,6)",
    },
}


@check("gold tables are not empty")
def gold_not_empty():
    counts = {name: table(gold, name).count() for name in ["sales", "sales_agg", "dq_kpi", "user_directory", "tr_auth_permissions"]}
    assert all(counts.values()), counts
    return counts


@check("gold.sales has the same rows as silver.sales")
def sales_counts_match():
    silver_rows, gold_rows = table(silver, "sales").count(), table(gold, "sales").count()
    assert silver_rows == gold_rows, f"silver={silver_rows} gold={gold_rows}"
    return gold_rows


@check("gold schemas match the contract")
def schemas_match():
    problems = {}
    for name, expected in GOLD_SCHEMAS.items():
        actual = dict(table(gold, name).dtypes)
        if actual != expected:
            problems[name] = {"missing_or_changed": {k: v for k, v in expected.items() if actual.get(k) != v}, "extra": sorted(set(actual) - set(expected))}
    assert not problems, problems


@check("gold.sales order_id is unique and not null")
def order_id_unique():
    sales = table(gold, "sales")
    nulls = sales.filter(F.col("order_id").isNull()).count()
    duplicates = sales.groupBy("order_id").count().filter("count > 1").count()
    assert nulls == 0 and duplicates == 0, f"null={nulls} duplicate={duplicates}"


@check("sales_agg reconciles with sales per company code")
def sales_agg_reconciles():
    detail = table(gold, "sales").groupBy("company_code").agg(F.sum("net_sales_eur").alias("detail"))
    aggregated = table(gold, "sales_agg").groupBy("company_code").agg(F.sum("net_sales_eur").alias("aggregated"))
    differences = (
        detail.join(aggregated, "company_code", "full")
        .filter(~F.col("detail").eqNullSafe(F.col("aggregated")))
        .collect()
    )
    assert not differences, [row.asDict() for row in differences]


@check("dq_kpi reconciles with dq_result")
def dq_kpi_reconciles():
    checked = (total(table(gold, "dq_result"), "records_checked"), total(table(gold, "dq_kpi"), "records_checked"))
    failed = (total(table(gold, "dq_result"), "records_failed"), total(table(gold, "dq_kpi"), "records_failed"))
    assert checked[0] == checked[1] and failed[0] == failed[1], {"checked": checked, "failed": failed}


@check("pass_rate is between 0 and 1")
def pass_rate_in_range():
    bad = table(gold, "dq_kpi").filter((F.col("pass_rate") < 0) | (F.col("pass_rate") > 1)).count()
    assert bad == 0, f"{bad} rows outside [0, 1]"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## 3. RLS expectations
# Data-level checks on the authorization tables, then the scope predicate from `fabriclab_lib.scope` (same rules as `sec.fn_scope`) evaluated for test personas.

# CELL ********************

permissions = table(gold, "tr_auth_permissions")
memberships = table(gold, "tr_auth_permissions_user_usergroups")
directory = table(gold, "user_directory")


@check("permission rows use EQ, BT or CP and BT has an upper bound")
def operators_valid():
    bad = permissions.filter(
        ~F.col("Operator").isin("EQ", "BT", "CP") | ((F.col("Operator") == "BT") & F.col("`Second Values`").isNull())
    ).count()
    assert bad == 0, f"{bad} invalid permission rows"


@check("a mapped g-controlling-all member exists")
def controller_exists():
    controllers = memberships.filter(F.col("Usergroup") == "g-controlling-all").join(directory, F.col("User") == F.col("user_id"))
    assert controllers.count() > 0


@check("an empty-scope persona exists (mapped user without dimension rows)")
def empty_scope_persona_exists():
    with_dimensions = permissions.filter(F.col("Criterion").isin("CompanyCode", "SalesOrg", "SalesOffice")).select(F.col("`User-ID`").alias("user_id"))
    bypass = memberships.filter(F.col("Usergroup") == "g-controlling-all").select(F.col("User").alias("user_id"))
    empty = directory.select("user_id").subtract(with_dimensions).subtract(bypass)
    assert empty.count() > 0, "no persona to prove that an empty scope returns zero rows"


@check("scope predicate per persona (fabriclab_lib)")
def scope_per_persona():
    try:
        from fabriclab_lib.scope import AuthTables, allowed
    except ImportError as error:
        raise Skip("fabriclab_lib is not attached to the environment of this notebook") from error
    def rows(frame):
        return [row.asDict() for row in frame.collect()]

    tables = AuthTables.from_rows(rows(directory), rows(permissions), rows(memberships))
    sales = table(gold, "sales").select("company_code", "sales_org", "sales_office").distinct().collect()
    upns = {row.user_id: row.upn for row in directory.collect()}

    def visible(upn):
        return [row for row in sales if allowed(tables, upn, row.company_code, row.sales_org, row.sales_office)]

    controller = memberships.filter(F.col("Usergroup") == "g-controlling-all").first()
    at_member = memberships.filter(F.col("Usergroup") == "g-sales-at").first()
    assert len(visible(upns[controller.User])) == len(sales), "controller must see every scope combination"
    at_rows = visible(upns[at_member.User])
    assert at_rows and {row.sales_org[:2] for row in at_rows} == {"AT"}, {row.sales_org for row in at_rows}
    assert visible("unmapped.tester@lab.test") == [], "unmapped user must see nothing"
    return {"combinations": len(sales), "g-sales-at": len(at_rows)}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## 4. Semantic model (DAX) tests with semantic link
# `sempy.fabric.evaluate_dax` and `evaluate_measure` query `sm_sales` over XMLA as the current user. Workspace admins, members and contributors bypass model RLS, so these tests compare totals; RLS of the model is tested in the report (`security_check` page) or with a Viewer test user.

# CELL ********************

if test_semantic_model:
    import sempy.fabric as fabric

    @check("DAX totals equal Spark totals")
    def dax_totals():
        dax = fabric.evaluate_dax(
            dataset=semantic_model,
            dax_string='EVALUATE ROW("NetSales", [NetSales], "QuantityKg", [QuantityKg], '
            '"RecordsChecked", [RecordsChecked], "RecordsFailed", [RecordsFailed])',
        )
        measured = {column.strip("[]"): value for column, value in dax.iloc[0].items()}
        expected = {
            "NetSales": total(table(gold, "sales"), "net_sales_eur"),
            "QuantityKg": total(table(gold, "sales"), "quantity_kg"),
            "RecordsChecked": total(table(gold, "dq_kpi"), "records_checked"),
            "RecordsFailed": total(table(gold, "dq_kpi"), "records_failed"),
        }
        differences = {
            name: (float(expected[name]), measured.get(name))
            for name in expected
            if measured.get(name) is None or abs(float(expected[name]) - float(measured[name])) > 0.01
        }
        assert not differences, differences
        return measured

    @check("NetSales per company code equals Spark")
    def dax_by_company():
        try:
            frame = fabric.evaluate_measure(semantic_model, measure="NetSales", groupby_columns=["sales[company_code]"])
        except Exception as error:
            if "403" not in str(error):
                raise
            raise Skip("evaluate_measure needs a user identity; the service principal gets 403") from error
        company_column = next(column for column in frame.columns if "company_code" in column)
        measured = {row[company_column]: float(row["NetSales"]) for _, row in frame.iterrows()}
        expected = {
            row.company_code: float(row.net)
            for row in table(gold, "sales").groupBy("company_code").agg(F.sum("net_sales_eur").alias("net")).collect()
        }
        differences = {
            code: (expected.get(code), measured.get(code))
            for code in set(expected) | set(measured)
            if expected.get(code) is None or measured.get(code) is None or abs(expected[code] - measured[code]) > 0.01
        }
        assert not differences, differences

    @check("PassRate equals 1 - failed / checked")
    def dax_pass_rate():
        dax = fabric.evaluate_dax(
            dataset=semantic_model,
            dax_string='EVALUATE ROW("PassRate", [PassRate], "RecordsChecked", [RecordsChecked], "RecordsFailed", [RecordsFailed])',
        )
        row = {column.strip("[]"): value for column, value in dax.iloc[0].items()}
        assert abs(row["PassRate"] - (1 - row["RecordsFailed"] / row["RecordsChecked"])) < 1e-9, row

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## 5. Results
# One row per check and run in `lh_gold.tests.test_results`; the exit value is the JSON summary that `runMultiple`, pipelines and `ops/run_item.py` read.

# CELL ********************

summary = {
    "run_id": run_id,
    "total": len(results),
    **{outcome: sum(1 for r in results if r["outcome"] == outcome) for outcome in ["passed", "failed", "error", "skipped"]},
    "failures": [r for r in results if r["outcome"] in ("failed", "error")],
}

if persist_results and results:
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {gold}.tests")
    (
        spark.createDataFrame([{**r, "run_id": run_id} for r in results], "name string, outcome string, detail string, seconds double, run_id string")
        .withColumn("run_at", F.current_timestamp())
        .write.mode("append")
        .saveAsTable(f"{gold}.tests.test_results")
    )

print(json.dumps(summary, indent=2, default=str))

if fail_on_error and summary["failures"]:
    raise AssertionError(json.dumps(summary, default=str))

notebookutils.notebook.exit(json.dumps(summary, default=str))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
