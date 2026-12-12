# dbt on the Warehouse

dbt Core project `fabriclab` builds the governed marts in the Warehouse `wh_gold` from the lakehouse `lh_gold`. Setup background: [dbt tutorial for Fabric Data Warehouse](https://learn.microsoft.com/en-us/fabric/data-warehouse/tutorial-setup-dbt). Full operating notes (variables, authentication modes, package quirks, Fabric dbt job item): [`dbt/README.md`](../dbt/README.md).

## Layout

```mermaid
flowchart LR
    SRC["lh_gold.dbo<br/>sources"] --> STG["staging<br/>views"]
    STG --> INT["intermediate<br/>views"]
    STG --> SEC["security<br/>tables"]
    INT --> MART["marts<br/>tables, contract enforced"]
    SEC --> HOOK["on-run-end<br/>apply_scope_security<br/>apply_kpi_grants"]
    MART --> HOOK
    classDef n fill:#e0f2fe,stroke:#0369a1,color:#111827
    classDef h fill:#fef9c3,stroke:#ca8a04,color:#111827
    class SRC,STG,INT,SEC,MART n
    class HOOK h
```

| Path | Content |
|---|---|
| [`dbt/models/staging`](../dbt/models/staging) | `stg_*` views: rename and cast. Sources in [`_sources.yml`](../dbt/models/staging/_sources.yml) |
| [`dbt/models/intermediate`](../dbt/models/intermediate) | `int_sales_margin`, `int_org_units`, `int_user_scope`, `int_group_denied_kpis` (views) |
| [`dbt/models/security`](../dbt/models/security) | `sec_user_directory`, `sec_auth_permissions`, `sec_auth_user_usergroups` (tables) |
| [`dbt/models/marts`](../dbt/models/marts) | `fct_sales`, `dim_company`, `mart_kpi_by_company`, `fct_dq_results`, `mart_dq_kpi` (tables, `contract.enforced`) and exposures `rpt_sales`, `rpt_dq` |
| [`dbt/macros/governance`](../dbt/macros/governance) | `lock_readers`, `apply_scope_security`, `apply_kpi_grants`, `drop_scope_security`, `_helpers` |
| [`dbt/macros`](../dbt/macros) | `generate_schema_name`, `scope_value_matches`, `drop_ci_schemas` |
| [`dbt/tests/singular`](../dbt/tests/singular), [`dbt/tests/generic`](../dbt/tests/generic) | Reconciliation tests and project-specific generic tests |

Materialization and schema per layer come from [`dbt/dbt_project.yml`](../dbt/dbt_project.yml). On `test` and `prod` the custom schema is used as is. On `dev` it gets the prefix from `DBT_SCHEMA` (`dbt_dev`, so `dbt_dev_marts`); CI uses `pr_<number>`.

## Adapter

- `dbt-fabric` 1.12 on dbt Core 1.12, locked in [`pipelines/requirements-dbt.txt`](../pipelines/requirements-dbt.txt) for GitHub and Azure DevOps.
- The adapter uses the `mssql-python` driver, so no ODBC driver install is needed. Ubuntu runners install `libltdl7 libkrb5-3 libgssapi-krb5-2`; macOS needs OpenSSL 3 on `DYLD_LIBRARY_PATH`.
- Sources use three-part names (`lh_gold.dbo.sales`) with lower-case table names, because the lakehouse SQL endpoint collation is case-sensitive.

## Profiles and targets

[`dbt/profiles.yml`](../dbt/profiles.yml) holds no secrets. `DBT_TARGET` selects the target (default `dev`).

| Target | Workspace | Schema | Workspace id variable | Written by |
|---|---|---|---|---|
| `dev` | `ws-fabriclab-dev` | `DBT_SCHEMA` prefix (`dbt_dev`), `pr_<number>` in PR checks | `FABRIC_WS_DEV` | Developer (`CLI` login), PR unit-test job |
| `test` | `ws-fabriclab-test` | `dbo` base, layer schemas as is | `FABRIC_WS_TEST` | Job `test` after a push to `main` |
| `prod` | `ws-fabriclab-prod` | `dbo` base, layer schemas as is | `FABRIC_WS_PROD` | Job `prod` after `test`, behind the environment approval |

All targets use database `wh_gold`, `DBT_FABRIC_AUTH=CLI` and `retries: 3`. CI logs in with `azure/login` through OIDC with one app per stage (`fabric-lab-cicd` for dev, `fabric-lab-cicd-test`, `fabric-lab-cicd-prod`), so no secret is stored. Azure DevOps runs the same stages in [`pipelines/dbt.yml`](../pipelines/dbt.yml) with service connections `sc-fabric-lab-cicd` (dev), `sc-fabric-lab-test` and `sc-fabric-lab-prod`.

### threads = 1

`threads` comes from `DBT_THREADS` and defaults to `1`. Parallel DDL on the Warehouse deadlocked on metadata locks, so the project builds one model at a time. Raise it only for a run that creates views only.

## Governance hooks

| Hook | Macro | What it generates |
|---|---|---|
| `on-run-start` | `lock_readers()` | `DENY SELECT ON SCHEMA` on every schema with a `meta.fact_view` or `meta.row_scope` model (`marts`) to every principal that holds an object `GRANT SELECT` there (from `sys.database_permissions`). The schema `DENY` wins over the object grants for the whole build |
| `on-run-start` | `drop_scope_security()` | Drops `security.scope_policy` and `security.fn_scope`. The function is schema-bound, so the tables it reads cannot be rebuilt while it exists |
| `on-run-end` | `apply_scope_security()` | Creates `security.fn_scope` (same logic as [`workspace/warehouse/03_rls.sql`](../workspace/warehouse/03_rls.sql)) and one security policy with a filter predicate on every model with `meta.row_scope`. The run fails when a scoped table is missing |
| `on-run-end` | `apply_kpi_grants()` | `GRANT`/`DENY SELECT` on each model with `meta.fact_view` from `TR_AUTH_PERMISSIONS_FACT_VIEW`; `DENY SELECT (column)` on each column with `meta.kpi` when not every group member has that KPI (`int_group_denied_kpis`) |
| `on-run-end` | `unlock_readers()` | Checks that `security.scope_policy` exists and is enabled and that every column with `meta.mask` is masked, then revokes the schema `DENY`s. When a check fails, readers stay denied |
| post-hook on `fct_sales` | `apply_column_masks()` | `ALTER COLUMN customer_id ADD MASKED` from `meta.mask`, only when the mask is missing |

- The vars `apply_security` and `apply_grants` (both `true` in `dbt_project.yml`) switch the hooks. The PR job sets both to `false`.
- The hooks run only for `dbt run` and `dbt build`. `dbt test`, `dbt compile` and the unit-test job do not touch security.
- A NULL value on a dimension that a user's restriction limits never matches, the same as in `03_rls.sql` and `fabriclab_lib.scope`. A table without that dimension passes `null` for it, so a user with a `SalesOffice` rule sees no rows of `dim_company`, `fct_dq_results` and `mart_dq_kpi`. `fct_sales.sales_org` and `sales_office` are `not_null`. [`tests/sql/test_dbt_scope.py`](../tests/sql/test_dbt_scope.py) renders `scope_function_sql()` and compares it with `03_rls.sql` on DuckDB.
- The macro `scope_value_matches()` implements `EQ`, `BT` and `CP` once. The RLS function and the model `int_user_scope` both call it, so the unit tests check the rule the Warehouse enforces.
- Preview without changes: `dbt run-operation print_scope_security` and `dbt run-operation print_kpi_grants`.
- Between `on-run-start` and `on-run-end` the marts have no security policy, but `lock_readers()` denies the whole schema to the reader principals, so readers see no rows instead of all rows. Reports on the marts fail for the length of the build. A failed model does not keep the lock, because `on-run-end` still runs on the old tables. When `apply_scope_security()` (missing scoped table) or `apply_kpi_grants()` fails, the `DENY` stays until the next successful `dbt build`. The policy is not kept on during the build, because the schema-bound `security.fn_scope` blocks the rebuild of the `security` tables and the policy blocks the swap of the mart tables.

Policy background: [row-level security](https://learn.microsoft.com/en-us/fabric/data-warehouse/row-level-security), [column-level security](https://learn.microsoft.com/en-us/fabric/data-warehouse/column-level-security). Concept and data model: [`governance.md`](governance.md).

## Tests

| Type | Count | Where |
|---|---|---|
| Generic, dbt core (`unique`, `not_null`, `accepted_values`, `relationships`) | 56 | `dbt/models/**/_*.yml` |
| Generic, `dbt_utils` | 13 | `dbt/models/**/_*.yml` |
| Generic, project (`non_negative`, `has_rows`, `tsql_expression_is_true`) | 4 | [`dbt/tests/generic`](../dbt/tests/generic) |
| Singular | 5 | [`dbt/tests/singular`](../dbt/tests/singular) |
| Unit tests | 9 | `dbt/models/**/_*unit_tests.yml` |
| Model contracts | 5 marts | `contract.enforced` in `dbt_project.yml` |

- Default severity is `error` (`data_tests` in `dbt_project.yml`).
- The `relationships` test is `warn` for `USR0040`: 5 permission rows point to a user that is missing from `user_directory` on purpose (the unmapped persona). RLS ignores these rows.
- Singular reconciliation tests: [`assert_kpi_mart_reconciles_with_spark_agg.sql`](../dbt/tests/singular/assert_kpi_mart_reconciles_with_spark_agg.sql) and [`assert_dq_kpi_reconciles_with_results.sql`](../dbt/tests/singular/assert_dq_kpi_reconciles_with_results.sql) compare the marts with the Spark outputs; [`assert_margin_matches_net_minus_cost.sql`](../dbt/tests/singular/assert_margin_matches_net_minus_cost.sql) checks margin = net sales minus cost of sales (tolerance `margin_tolerance_eur`); two more check the scope matrix.
- Data tests in `dbt build` run before `on-run-end`, so they see all rows. A later `dbt test` sees only the rows of the running principal.

## CI job

[`.github/workflows/dbt.yml`](../.github/workflows/dbt.yml) runs on changes in `dbt/**`.

| Job | Trigger | Steps |
|---|---|---|
| `parse` | Every run | `dbt deps`, `dbt parse --no-partial-parse`, list unit tests. No connection |
| `unit-tests` | Pull request, environment `dev` | OIDC login, `dbt run --empty` into `pr_<number>_*` schemas with security off, `dbt test --select test_type:unit`, `drop_ci_schemas` (always) |
| `test` | Push to `main`, environment `test` | `dbt build`, `dbt docs generate`, upload artifacts |
| `prod` | After `test`, environment `prod` (approval) | `dbt build`, `dbt docs generate`, upload artifacts |

The Airflow DAG `dag_pl_daily_then_dbt` (`workspace/af_orchestration.ApacheAirflowJob`) is the design for one schedule: `pl_daily`, then dbt. It is published to the dev workspace and was never run, see "Known limits" in the [README](../README.md).

## Live result

- `dbt build` on `dev`: 108 pass, 1 warn (the `USR0040` relationships test), 0 error.
- The `dbt` workflow is green for `test` and `prod` on `main`.
