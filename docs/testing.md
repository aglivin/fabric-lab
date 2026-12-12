# Testing Fabric code

This lab tests every layer of the platform. Fast checks run on a laptop and on every pull request. Slower checks run in a Fabric workspace after a deployment. Each test has a clear owner and a clear place to run.

## Test pyramid

| Level | What it proves | Tooling | Where it runs | Speed |
|---|---|---|---|---|
| 1. Unit (Python) | Transformation and scope logic is correct on small DataFrames | `pytest`, local `pyspark`, `chispa` (`tests/unit`) | laptop, PR CI | seconds |
| 2. Unit (SQL logic) | The RLS predicate `sec.fn_scope` returns the right rows | DuckDB runs the T-SQL predicate text (`tests/sql/test_rls.py`) | laptop, PR CI | seconds |
| 3. Static item tests | Item folders, `.platform`, PBIR, TMDL, deploy parameters are valid | `pytest` (`tests/items`, `tests/reports`, `tests/deploy`) | laptop, PR CI | seconds |
| 4. SQL database tests | `sqldb_app` constraints and views behave as designed | assertion procedures `test_app.test_*` (`tests/integration/sqldb`) | test workspace, after deploy | seconds |
| 5. Warehouse assertions | Deployed `wh_gold` is secure and reconciles with `lh_gold` | zero-row SQL files (`tests/integration/warehouse`) + `run_sql_assertions.py` | test workspace, after deploy | ~1 min |
| 6. In-Fabric integration | The notebooks run end to end, data and DAX measures reconcile | `nb_90_tests` notebook, `notebookutils`, semantic link | test workspace (UI, pipeline, CI) | minutes |
| 7. Manual / visual | A report shows the right rows for a test user | `rpt_sales` page `security_check`, sign-in as a synthetic user | test workspace | manual |

The rule of the pyramid: put each check on the lowest level that can prove it. Logic goes to level 1 or 2. Only facts that need the real service (permissions, Direct Lake, cross-database queries, RLS for a real identity) go to levels 4 to 7.

## What runs where

| Trigger | Workflow | Checks |
|---|---|---|
| `git commit` on a laptop | none | `uv run --with "pyspark==3.5.*" --with pytest --with chispa --with duckdb --with "pandas<3" pytest tests/unit tests/sql` |
| Pull request | `ci.yml`, `pr.yml` | levels 1 to 3; the runner tests in `tests/integration` (mocked, no connection) |
| Deploy to test finished | `integration.yml` (trigger `workflow_run` on `deploy`, or `workflow_call`) | levels 4 to 6 against `ws-fabriclab-test`, JUnit published as a check |
| Daily load | `pl_daily` → optional notebook activity `nb_90_tests` | level 6 on the real data of that day |
| Ad hoc | Fabric UI: open `nb_90_tests`, **Run all** | level 6, results in `lh_gold.tests.test_results` |

`integration.yml` also has a `workflow_call` trigger. To block a production deploy on failed integration tests, call it from `deploy.yml` as a job between `test` and `prod` (`prod: needs: [test, integration]`). With only the `workflow_run` trigger the checks run after the whole `deploy` workflow, so they report but do not gate `prod`.

## Level 1: Python unit tests with local Spark

The transformation logic of `nb_02_silver` and `nb_03_gold` is copied into the package `lib/fabriclab_lib`:

| Module | Functions | Source |
|---|---|---|
| `schemas.py` | `SCHEMAS` (keys and types per table) | `nb_02_silver` |
| `silver.py` | `cast_types`, `drop_null_keys`, `deduplicate_latest`, `to_silver` | `nb_02_silver` |
| `gold.py` | `sales_agg`, `dq_kpi` | `nb_03_gold` |
| `scope.py` | `AuthTables`, `allowed`, `matches` (pure Python, no Spark) | `workspace/warehouse/03_rls.sql` |

Tests use a session-scoped local `SparkSession` (`tests/unit/conftest.py`), DataFrames with 1 to 20 rows and `chispa.assert_df_equality`. Without `pyspark` installed the Spark tests are skipped, so the default `pytest` run in CI stays fast.

```bash
uv run --with "pyspark==3.5.*" --with pytest --with chispa --with duckdb --with "pandas<3" pytest -q tests/unit
```

Pin `pyspark` to the Spark version of the Fabric runtime (Runtime 1.3 = Spark 3.5). The test `test_unparseable_value_fails_the_job_under_ansi_mode` shows why: Spark 4 enables ANSI mode by default, so a bad decimal string fails the job instead of becoming `NULL`. The same code behaves differently on a different Spark version.

`test_python_scope_equals_warehouse_sql_scope_for_every_user` is a parity test. For every user in `data/user_directory.csv` it compares the Python predicate with the T-SQL predicate executed in DuckDB. When someone changes one implementation and not the other, the test fails.

### Package the code as a wheel and attach it to `env_spark`

```bash
uv build lib --wheel -o dist
```

The result is `dist/fabriclab_lib-0.1.0-py3-none-any.whl`. Notebooks import it after it is published in the Environment `env_spark`:

| Way | Supported | Notes |
|---|---|---|
| Fabric UI | yes | Environment → **Custom libraries** → Upload `.whl` → **Publish**; attach `env_spark` to the notebook or as workspace default |
| REST API | yes | Upload the file to the staging libraries of the environment, then call the publish endpoint of the environment |
| Item definition (Git, `fabric-cicd`, `updateDefinition`) | yes | The definition of an Environment has the part `Libraries/CustomLibraries/<name>.whl` (Base64), next to `Libraries/PublicLibraries/environment.yml` and `Setting/Sparkcompute.yml` |
| Terraform `fabric_environment` | no | The resource has only `display_name`, `description`, `folder_id`, `tags`; `fabric_spark_environment_settings` manages compute only. Terraform creates the empty Environment, the CI/CD step publishes the library. |
| Inline `%pip install <path>.whl` | yes, per session | Good for a quick test from `lh_gold/Files/libs`; not for scheduled runs (slower start, no version control of the session) |

After the publish, a notebook uses the same code as the tests:

```python
from fabriclab_lib.gold import sales_agg
from fabriclab_lib.silver import to_silver
```

The notebooks of this lab still contain their own copy of the logic. A follow-up step (owner of the notebooks) changes `nb_02_silver` and `nb_03_gold` to import the package; then the unit tests cover the production code directly.

## Level 2: SQL unit tests

There are three options. They differ in where the engine runs.

### a) Engine-independent: DuckDB (in use)

`tests/sql/test_rls.py` reads the body of `sec.fn_scope` from `workspace/warehouse/03_rls.sql`, replaces T-SQL details (`[col]` quotes, `USER_NAME()`) and runs it in DuckDB against small tables. This tests the logic of the predicate on every pull request, in milliseconds. Limit: it does not test T-SQL syntax, permissions or the security policy itself. Level 5 covers those.

### b) tSQLt in SQL database in Fabric: not supported

tSQLt installs a CLR assembly (`tSQLtCLR`) and needs `clr enabled`. SQL database in Fabric shares the engine of Azure SQL Database, and Azure SQL Database does not support SQL CLR (`sp_configure 'clr enabled'` fails with error 40510). The Fabric feature comparison for SQL database does not list CLR at all, and it marks `EXECUTE AS` as not supported. Microsoft's own tSQLt sample for Azure SQL CI/CD runs the tests in a SQL Server 2022 container, not in the cloud database.

So this lab uses two replacements:

1. **Plain assertion procedures in the test database** (`tests/integration/sqldb/test_app.sql`). Each procedure `test_app.test_*` arranges data, acts and calls `THROW` when the expectation fails. `test_app.run_all` runs every test inside its own transaction, rolls it back and returns one row per failed test. The runner treats that result like any other zero-row assertion.
2. **tSQLt in a container (optional)**. Because `sqldb_app` is an SDK-style SQL project (`sqldb.sqlproj`), CI can build the `.dacpac`, deploy it to a `mcr.microsoft.com/mssql/server:2022-latest` service container, install tSQLt there and run full tSQLt test classes (`tSQLt.FakeTable`, `tSQLt.SpyProcedure`). This tests the code, not the Fabric service.

Run the `sqldb_app` tests only in the test workspace: they insert rows (then roll back) and consume `IDENTITY` values.

### c) Post-deploy assertions for the Warehouse

Every file in `tests/integration/warehouse/*.sql` is one read-only query. **Zero rows means pass.** Any row is a failure and is printed in the report. The file name is the test name.

| File | Checks |
|---|---|
| `rls_policy_enabled.sql` | `sec.scope_policy` is enabled and has a filter predicate on `sales`, `sales_agg`, `dq_result`, `dq_kpi` |
| `rls_unmapped_identity_sees_zero.sql` | The runner identity is not in `sec.user_directory` and sees 0 rows in every RLS table and view |
| `reconcile_counts_with_lh_gold.sql` | Row counts of `wh_gold` equal `lh_gold`; for RLS tables the expectation depends on the identity (all rows for `g-controlling-all`, 0 rows for unmapped) |
| `sales_agg_reconciles_with_sales.sql` | Net sales and quantity per company code are the same in `sales` and `sales_agg` |
| `no_null_or_duplicate_keys.sql` | No NULL or duplicate keys; no NULL scope columns; only `EQ`/`BT`/`CP` operators, `BT` has an upper bound |
| `cls_and_ddm_deployed.sql` | Column `DENY` for the KPI restrictions exists; `customer_id` is masked |
| `views_are_queryable.sql` | Every gold view compiles (`SELECT TOP 0`) |

RLS in the Warehouse also applies to workspace Admins, Members and Contributors. The CI service principal is not in `sec.user_directory`, so it is the natural "unmapped user": it must see 0 rows. Therefore the count reconciliation of RLS tables does not compare the CI view of `wh_gold` with `lh_gold`. The SQL analytics endpoint of `lh_gold` has no RLS, and `nb_90_tests` reads the Delta files directly, which is not filtered by Warehouse RLS either.

### The runner

`tests/integration/run_sql_assertions.py`:

- gets a Microsoft Entra token with `AzureCliCredential` for the scope `https://database.windows.net/.default` and passes it to `mssql-python` as `SQL_COPT_SS_ACCESS_TOKEN` (no password, no connection secret);
- runs `--setup` scripts first (split on `GO`), then every assertion; for multi-batch files the last result set counts;
- prints PASS / FAIL per test, writes JUnit XML (`--junit`) and exits with 1 when any assertion fails or errors;
- `--dry-run` parses all files and writes a skipped report without a connection.

```bash
az login --tenant <tenant-id> --allow-no-subscriptions
uv run --with-requirements ops/requirements.txt python tests/integration/run_sql_assertions.py \
  --server <warehouse-sql-endpoint> --database wh_gold \
  --assertions tests/integration/warehouse --junit reports/warehouse.xml

uv run --with-requirements ops/requirements.txt python tests/integration/run_sql_assertions.py \
  --server <sqldb-server>,1433 --database <sqldb-database-name> \
  --setup tests/integration/sqldb/test_app.sql --assertions tests/integration/sqldb/run_tests.sql
```

The SQL endpoint host is in the item settings (**Copy SQL connection string**). The service principal needs the tenant setting *Service principals can use Fabric APIs* and a workspace role in the test workspace.

## Level 6: test notebook in Fabric (`nb_90_tests`)

The notebook is an ordinary item in `workspace/`, so it is deployed with the others. It runs:

1. Optional (`run_pipeline = True`): `notebookutils.notebook.runMultiple` with a DAG `nb_01 → nb_02 → nb_04 → nb_03`, the same order as `pl_daily`.
2. Data checks: tables not empty, silver/gold counts, gold schema contract, unique keys, `sales_agg` and `dq_kpi` reconcile.
3. RLS expectations: valid operators, a mapped controller and an empty-scope persona exist; with `fabriclab_lib` attached, the scope predicate is evaluated for a controller, a `g-sales-at` member and an unmapped user.
4. DAX tests with semantic link: `sempy.fabric.evaluate_dax` and `evaluate_measure` on `sm_sales` (`NetSales`, `QuantityKg`, `RecordsChecked`, `RecordsFailed`, `PassRate`, `NetSales` per company code) against Spark totals.
5. Results: one row per check in `lh_gold.tests.test_results`, a JSON summary as exit value. With `fail_on_error = True` a failure fails the run.

Run it from:

- **the UI**: open the notebook, set parameters in the parameters cell, **Run all**; read the printed PASS/FAIL lines;
- **a pipeline**: Notebook activity with base parameters (`run_pipeline`, `test_semantic_model`); the activity output contains the exit value;
- **CI**: `python ops/run_item.py notebook nb_90_tests --workspace ws-fabriclab-test` (used by `integration.yml`; the job fails when the notebook run fails).

Semantic link connects as the user that runs the notebook. Admins, Members and Contributors bypass model RLS, so the DAX tests compare totals. Test the role `dynamic_scope` with a Viewer test user in the report, or with *View as* in the model.

## How to write a test in the Fabric UI

1. Put the code under test into a function (or into `fabriclab_lib`), not into top-level cell code.
2. In `nb_90_tests`, add a cell with one function per expectation and the decorator `@check("readable name")`. Use plain `assert` with a message that shows the actual values. Return a value to log it as detail. Raise `Skip("reason")` when a precondition is missing.
3. Keep the data small and deterministic: filter to a test company code or build a DataFrame with `spark.createDataFrame` in the cell.
4. Never write to production tables from a test; write test output only to the `tests` schema.
5. Commit the notebook through Git integration or the repo, then add the same logic as a unit test in `tests/unit` when it does not need the service.

Alternative styles: `ipytest` (`%pip install ipytest`, then `%%ipytest` cells) runs real pytest inside a notebook; Great Expectations or `sempy` data-quality checks fit long-running data contracts better than unit tests.

## Limits

- No local Fabric emulator: `notebookutils`, the Variable Library, OneLake shortcuts, Direct Lake and the SQL endpoint exist only in the service. Keep them out of the functions under test.
- Local Spark is open-source Spark. Fabric adds V-Order, the native execution engine, Delta defaults and its own Delta version; test semantics locally, test performance and Delta features in Fabric.
- tSQLt does not run in SQL database in Fabric or in the Warehouse (no CLR). Use assertion procedures or a SQL Server container.
- SQL database in Fabric does not support `EXECUTE AS`; in the Warehouse, impersonation of Entra users is not a practical test tool either. Do not rely on impersonation in SQL: test RLS logic with DuckDB, the policy wiring with `rls_policy_enabled.sql`, the effect with the unmapped CI identity, and user-specific results with a real test user.
- Semantic link and `runMultiple` consume capacity units; run `nb_90_tests` with `run_pipeline = False` for quick checks.
- Warehouse metadata can lag a few seconds after a Lakehouse write (SQL endpoint sync). Run the assertions after the load finished, not in parallel with it.
