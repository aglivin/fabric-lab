# dbt on Fabric Warehouse `wh_gold`

dbt Core project `fabriclab` that builds governed marts in the Fabric Warehouse `wh_gold`
from the lakehouse `lh_gold`. Adapter: `dbt-fabric` 1.12 (dbt Core 1.12). The adapter now
uses the `mssql-python` driver, so no ODBC driver install is needed.

## Layers

| Layer | Schema (test/prod) | Materialization | Models |
|---|---|---|---|
| sources | `lh_gold.dbo` | - | `sales`, `sales_agg`, `dq_result`, `dq_rule`, `dq_kpi`, `tr_auth_permissions*`, `user_directory` |
| staging | `staging` | view | `stg_*`: rename, cast to bounded types |
| intermediate | `intermediate` | view | `int_sales_margin`, `int_org_units`, `int_user_scope`, `int_group_denied_kpis` |
| security | `security` | table | `sec_user_directory`, `sec_auth_permissions`, `sec_auth_user_usergroups` |
| marts | `marts` | table, contract enforced | `fct_sales`, `dim_company`, `mart_kpi_by_company`, `fct_dq_results`, `mart_dq_kpi` |

Sources are read with cross-database three-part names (`lh_gold.dbo.sales`). The lakehouse
SQL endpoint uses a case-sensitive collation, so the source names are lower case
(`tr_auth_permissions`, not `TR_AUTH_PERMISSIONS`).

Schema names: on `test` and `prod` the custom schema is used as is. On `dev` it gets the
prefix from `DBT_SCHEMA` (default `dbt_dev`, so `dbt_dev_marts`). CI uses `pr_<number>`.

Exposures `rpt_sales` and `rpt_dq` document the reports that consume the marts.

## Governance

Ownership boundary: Terraform owns Fabric items, workspace roles and Entra groups. dbt owns
the schemas `staging`, `intermediate`, `security`, `marts` in `wh_gold` and the security
objects on them. The phase 1 scripts in `workspace/warehouse/*.sql` own `dbo.*` and `sec.*`.
The two sets do not overlap.

The scope rules come from the auth tables. dbt applies them in two hooks:

- `on-run-start`: `lock_readers()` runs `DENY SELECT ON SCHEMA` on the `marts` schema for every
  principal that holds an object `GRANT SELECT` there. The schema `DENY` wins over the grants.
- `on-run-start`: `drop_scope_security()` drops `security.scope_policy` and
  `security.fn_scope`. The function is schema-bound, so the tables it reads cannot be
  rebuilt while it exists.
- `on-run-end`: `apply_scope_security()` creates `security.fn_scope` with the same logic as
  `workspace/warehouse/03_rls.sql`, then one security policy with a filter predicate on
  every model that has `meta.row_scope`. The policy fails the run if a scoped table is missing.
- `on-run-end`: `apply_kpi_grants()` generates GRANT/DENY like `gen_grants.py`:
  - `GRANT`/`DENY SELECT` on each model with `meta.fact_view`, from `TR_AUTH_PERMISSIONS_FACT_VIEW`.
  - `DENY SELECT (column)` on every column with `meta.kpi` when not every group member has
    that KPI (`int_group_denied_kpis`).
  - `DENY SELECT ON SCHEMA` on `staging`, `intermediate` and `security` for every group. They hold
    the auth tables and unmasked rows. The schema-bound policy still reads `security` for readers.
- `on-run-end`: `unlock_readers()` checks that the policy exists and is enabled and that every
  column with `meta.mask` is masked, then revokes the schema `DENY`s. When a check fails, readers
  stay denied.

The post-hook `apply_column_masks()` on `fct_sales` adds the dynamic data mask from `meta.mask`
(`customer_id`, same function as `workspace/warehouse/04_ddm.sql`) after each build. `UNMASK` is a
database grant in `04_ddm.sql`, so it also covers the mart.

The hooks run only for `dbt run` and `dbt build`, and only when the vars `apply_security` and
`apply_grants` are true. `dbt test`, `dbt compile` and the CI unit-test job do not touch security.

The scope predicate is one macro, `scope_value_matches()` (`EQ`, `BT`, `CP`). Both the RLS
function and the model `int_user_scope` use it. So the unit tests on `int_user_scope` test the
same rule that the warehouse enforces.

Preview the generated SQL without changing anything:

```bash
dbt run-operation print_scope_security
dbt run-operation print_kpi_grants
```

Consequences to know:

- Between `on-run-start` and `on-run-end` the marts have no security policy. The schema `DENY`
  from `lock_readers()` hides all rows from readers instead, so reports on the marts fail during
  the build. When `apply_scope_security()` or `apply_kpi_grants()` fails, the `DENY` stays.
- RLS applies to the account that runs dbt too. Data tests inside `dbt build` run before
  `on-run-end`, so they see all rows. A later separate `dbt test` sees only the rows of the
  running principal (zero for the lab admin and the CI service principal).
- `dim_company`, `fct_dq_results` and `mart_dq_kpi` are filtered on company code only, as
  `dq_result` and `dq_kpi` in phase 1. The missing dimensions are passed as `null`, and `null`
  never matches a rule, so a user with only a sales org rule sees no rows there (same as phase 1).

## Tests

| Type | Count | Where |
|---|---|---|
| Generic, dbt core (`unique`, `not_null`, `accepted_values`, `relationships`) | 56 | `models/**/_*.yml` |
| Generic, `dbt_utils` (`unique_combination_of_columns`, `accepted_range`) | 13 | `models/**/_*.yml` |
| Generic, project (`non_negative`, `has_rows`, `tsql_expression_is_true`) | 4 | `tests/generic` |
| Singular | 5 | `tests/singular` |
| Unit tests (dbt 1.8+ `unit_tests:`) | 9 | `models/**/_*unit_tests.yml` |
| Model contracts | 5 marts | `contract.enforced` in `dbt_project.yml` |

Unit tests cover the scope logic (EQ/BT/CP, AND inside a restriction and OR across
restrictions, empty scope returns zero rows, `g-controlling-all` sees all), the margin
calculation, the weighted margin percentage, the pass rate and the KPI deny rule.

Singular tests reconcile the dbt marts with the Spark outputs (`sales_agg`, `dq_kpi`), check
margin = net sales - cost of sales, and check the scope matrix.

One relationship test is `warn`: 5 permission rows point to a user that is missing from
`user_directory` (`USR0040`, `PRM00154` to `PRM00158`). `datagen` leaves the last user out of the
directory on purpose as the unmapped persona. RLS ignores these rows.

Package compatibility on `dbt-fabric` 1.12:

- `dbt_expectations` is not used. Its tests return boolean expressions, which T-SQL cannot
  select (`expect_column_values_to_be_between`, `expect_table_row_count_to_be_between` fail).
- `dbt_utils.expression_is_true` and `dbt_utils.at_least_one` fail (the adapter shims emit
  `limit` or unnamed columns). The project has its own `tsql_expression_is_true` and `has_rows`.
- Unit test fixtures with `rows: []` compile to `limit 0`. Use `format: sql` with
  `where 1 = 0` for empty inputs and expectations.
- A failed unit test can leave `<test>__dbt_tmp` in the model schema. Drop it before the rerun.

## Profiles and authentication

`profiles.yml` holds no secrets. Every connection value comes from an environment variable
or is a public name.

| Variable | Default | Use |
|---|---|---|
| `DBT_TARGET` | `dev` | `dev`, `test` or `prod` |
| `FABRIC_WS_DEV` / `FABRIC_WS_TEST` / `FABRIC_WS_PROD` | empty | Workspace id. When empty, the adapter finds the workspace by `workspace_name` (`ws-fabriclab-<stage>`) |
| `DBT_FABRIC_HOST` | empty | SQL endpoint. When empty, the adapter reads it from the Fabric API |
| `DBT_SCHEMA` | `dbt_dev` | Schema prefix on `dev` |
| `DBT_FABRIC_AUTH` | `CLI` | Authentication mode |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | empty | Only for service principal or workload identity |
| `DBT_THREADS` | `1` | Concurrent DDL on Fabric deadlocks on metadata locks; keep 1 unless the run is views only |

Authentication modes in `dbt-fabric` 1.12: `CLI` (Azure CLI login), `ActiveDirectoryInteractive`
(browser), `ActiveDirectoryDefault` / `auto`, `ServicePrincipal` (needs `client_secret`, avoid),
`environment`, `ActiveDirectoryMsi`, `workload_identity` (federated token from a URL or file),
`fabricnotebook` (inside Fabric). CI uses `CLI` after an OIDC login, so no secret is stored.

## Run locally

```bash
export AZURE_CONFIG_DIR=$HOME/.azure-fabric-lab
az login --tenant <tenant-id>
export DBT_PROFILES_DIR=$PWD
cd dbt
uv run --with-requirements ../pipelines/requirements-dbt.txt dbt deps
uv run --with-requirements ../pipelines/requirements-dbt.txt dbt build
uv run --with-requirements ../pipelines/requirements-dbt.txt dbt docs generate && uv run --with-requirements ../pipelines/requirements-dbt.txt dbt docs serve
```

On macOS `mssql-python` needs OpenSSL 3 on the library path:
`export DYLD_LIBRARY_PATH=$(brew --prefix openssl@3)/lib`. On Ubuntu install
`libltdl7 libkrb5-3 libgssapi-krb5-2`.

## CI/CD

GitHub (`.github/workflows/dbt.yml`):

- Every run: `dbt deps`, `dbt parse`, list unit tests. No connection needed.
- Pull request: OIDC `azure/login` in environment `dev`, `dbt run --empty` into `pr_<number>_*`
  schemas with security off, `dbt test --select test_type:unit`, then `drop_ci_schemas`.
  Unit tests need the input relations to exist, and `--empty` creates them without data.
- `main`: `dbt build` on `test`, then on `prod` (environment approval), then `dbt docs generate`;
  the artifacts are uploaded.

Azure DevOps (`pipelines/dbt.yml`): same stages with `AzureCLI@2` and service connections
`sc-fabric-lab-cicd` (dev), `sc-fabric-lab-test`, `sc-fabric-lab-prod`, variable groups `fabric-lab-test` / `fabric-lab-prod`.

Prerequisites outside this folder:

- GitHub environment `dev` with a federated credential `repo:<repo>:environment:dev` on the
  app `fabric-lab-cicd` (`infra/bootstrap`), and variable `FABRIC_WS_DEV`.
- The service principal of each stage needs Contributor on its own workspace, and Entra groups `g-*` must be
  resolvable in the warehouse for the GRANT/DENY statements.
- Azure Repos ignores the `pr:` trigger. Add a build validation branch policy on `main`.

## Fabric dbt job item

Fabric has a native **dbt job** item (Data Factory workload, generally available, Fusion 2.0
in preview). It runs dbt Core in a managed runtime, with a schedule, monitoring and a
**dbt job activity** for pipelines (`pl_daily` can chain it after `nb_03_gold`).

How it differs from this project:

- Runtime V1.0 ships `dbt-fabric` 1.10 on dbt Core 1.11, not 1.12. This project needs dbt
  1.10.5+ (`arguments:` in tests), so it runs there, but check the adapter shims again.
- The connection comes from the item **Adapter settings** (Microsoft Entra OAuth connection and
  a schema), not from `profiles.yml`. The target name differs, so `generate_schema_name` adds
  a prefix to the item schema. Set the item schema to the wanted prefix.
- A project from GitHub must have `dbt_project.yml` in the repository root, and GitHub access
  uses a classic PAT only. This repo keeps the project in `dbt/`, so use a mirror repo or
  copy the project into the item.
- One run may take at most one hour; there is no artifact cache between runs.
- With workspace outbound access protection on, public and Git dbt packages are blocked
  (`dbt_utils` would need to be vendored).

Use it for scheduled `dbt build` inside Fabric. Keep GitHub/ADO for PR checks and promotion.
Sources:
[dbt job overview](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview),
[configure a dbt job](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-configure),
[dbt job activity](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-activity).
