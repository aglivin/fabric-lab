# Runbook

How to deploy, test and keep GitHub and Azure DevOps in sync. The last section lists the problems we hit on live Fabric and how we fixed them.

## 1. Deploy

### Infrastructure

Apply the Terraform stacks in this order: `bootstrap` → `fabric` → `release` → `governance` → `azure` → `devops`. Commands and sign-in: [README, Quick start](../README.md#quick-start), [`terraform.md`](terraform.md), and the README of each stack.

### Items with `fabric-cicd`

Normal path: merge to `main`. `deploy.yml` (GitHub) or `pipelines/deploy.yml` (ADO) deploys to `test`, then waits for approval and deploys to `prod`.

Manual deploy from a laptop:

```sh
export AZURE_CONFIG_DIR=$HOME/.azure-fabric-lab
az login --tenant <tenant-id> --allow-no-subscriptions
uv run --with-requirements deploy/requirements.txt python deploy/deploy.py \
  --environment test --workspace-id <test workspace id> --repo-dir workspace
```

- `deploy.py` publishes the types in `ITEM_TYPES` and then removes orphan items (`unpublish_all_orphan_items`).
- `deploy/parameter.yml` replaces placeholder GUIDs (`00000000-0000-0000-0000-0000000000xx`) with the ids of the target workspace. `tests/deploy/test_parameter.py` fails when a placeholder has no rule for an environment.
- Warehouse SQL is not a `fabric-cicd` item. Run `workspace/warehouse/00_schemas.sql` to `05_cls_factview_generated.sql` in order on `wh_gold` (or the dbt project). `01_load.sql` drops the security policy, so always run `03_rls.sql` after a load.

**Deploy only from a clean worktree.** `fabric-cicd` publishes whatever is in `workspace/` on disk, and removes items that are not there. An uncommitted or half-edited item folder goes to the workspace; a folder that another branch deleted removes the live item. Before a manual deploy run `git status --short workspace deploy` and expect no output, or deploy from a fresh `git worktree add` of the commit you want.

### Rollback

Run the deploy workflow on the last good commit (`workflow_dispatch`, or run the ADO pipeline on that commit), then revert the bad PR. Data is not rolled back; use Delta time travel. Details: [`cicd.md`](cicd.md#4-promotion-parameterization-rollback-secrets).

## 2. Run tests

### Local and PR

```sh
uv run --python 3.12 --with-requirements deploy/requirements.txt --with pyyaml \
  --with "pyspark==3.5.*" --with chispa --with duckdb --with "pandas<3" --with jsonschema --with requests pytest -q
```

| Suite | Command |
|---|---|
| Unit (PySpark, needs Java 17) | `uv run --python 3.12 --with "pyspark==3.5.*" --with pytest --with chispa --with duckdb --with "pandas<3" pytest -q tests/unit` |
| SQL logic of `sec.fn_scope` (DuckDB) | `... pytest -q tests/sql` |
| Item format, reports, parameters | `uv run --with pyyaml pytest -q tests/items tests/reports tests/deploy` |
| Governance | `cd tests/governance && terraform init -backend=false && terraform test`, then `uv run pytest tests/governance` |
| Terraform syntax | `terraform fmt -check -recursive infra` and `terraform -chdir=infra/<stack> init -backend=false && terraform -chdir=infra/<stack> validate` |

### Integration (test workspace, after a deploy)

`integration.yml` runs after `deploy` (or by `workflow_dispatch`). By hand:

```sh
uv run --with azure-identity --with mssql-python python tests/integration/run_sql_assertions.py \
  --server <warehouse SQL endpoint> --database wh_gold \
  --assertions tests/integration/warehouse --junit reports/warehouse.xml

uv run --with azure-identity --with mssql-python python tests/integration/run_sql_assertions.py \
  --server <sqldb server>,1433 --database <sqldb database> \
  --setup tests/integration/sqldb/test_app.sql --assertions tests/integration/sqldb/run_tests.sql

python ops/run_item.py notebook nb_90_tests --workspace ws-novademo-test
```

Every Warehouse assertion is a query; zero rows means pass. The CI service principal is not in `user_directory`, so it must see 0 rows in every RLS table.

### In the Fabric UI with `nb_90_tests`

1. Open `nb_90_tests` in the workspace.
2. In the parameters cell set `run_pipeline` (`True` runs `nb_01 → nb_02 → nb_04 → nb_03` with `runMultiple`), `test_semantic_model` and `fail_on_error`.
3. Click **Run all**. Read the PASS/FAIL lines.
4. Results: one row per check in `lh_gold.tests.test_results`; the exit value is a JSON summary.

Semantic link runs as you. Admins, Members and Contributors bypass model RLS; test the role `dynamic_scope` with a Viewer test user or *View as*. Details: [`testing.md`](testing.md).

## 3. GitHub and Azure DevOps sync

```mermaid
flowchart LR
    DEV["Developer"] --> PR["GitHub PR<br/>pr.yml"] --> MAIN["GitHub main"]
    MAIN --> DEP["deploy.yml<br/>test, prod"]
    MAIN --> MIR["mirror-ado.yml<br/>OIDC as fabric-lab-cicd"]
    MIR --> ADO["Azure Repos main"]
    ADO --> PIPE["fabric-lab-ci<br/>fabric-lab-deploy"]
    ADO --> WS["ws-novademo-ado<br/>Fabric Git integration"]
```

- GitHub is the source of truth. `mirror-ado.yml` runs on every push to `main`. It signs in with OIDC as `fabric-lab-cicd`, gets an Azure DevOps token (`499b84ac-1321-427f-aa17-267ca6975798`) and pushes `$GITHUB_SHA` to `refs/heads/main` of the ADO repo.
- The push is not forced. If ADO `main` has its own commits, the job fails. Fix: merge the ADO commits into GitHub through a PR, or reset ADO `main` on purpose.
- The service principal is an ADO user (Basic) with `PolicyExempt` on the repo, so the mirror push passes the branch policies (`infra/devops/repo.tf`).
- First seed (one time): push all branches and tags with an Entra token, see [`infra/devops/README.md`](../infra/devops/README.md).
- Commits made from the Fabric UI in `ws-novademo-ado` land in ADO only. Bring them to GitHub with a PR, or the next mirror push fails.

## 4. Troubleshooting

Problems we hit on live Fabric (November to December 2026). "Evidence" points to the fix in the repo.

| Symptom | Cause | Fix | Evidence |
|---|---|---|---|
| UDF publish fails on a parameter name | User data function parameter names cannot contain `_` | Rename the parameter (`usergroup`); keep connection aliases alphanumeric (`sqlapp`, `whgold`) | commit `fix: rename UDF parameter, Fabric forbids underscores in parameter names`; `workspace/udf_*` |
| `DeployCooldownBlock ... Please wait N second(s)` | Fabric blocks a second UDF publish for a short time | `deploy.py` parses `N`, waits `N + 5` s and retries up to 4 times | `deploy/deploy.py` (`publish_with_cooldown_retry`), `tests/deploy/test_parameter.py` |
| UDF connection to `sqldb_app` is invalid | The data source type for a Fabric SQL database is `SqlDbNative`, not `SQLDatabase` | `"artifactType": "SqlDbNative"` in `definition.json` | `workspace/udf_access_request.UserDataFunction/definition.json` |
| Materialized lake view creation fails in `nb_03_gold` | MLV conflicts with Delta column mapping (change data feed) | Unset the column-mapping defaults before `CREATE MATERIALIZED LAKE VIEW`; drop the MLV before rewriting the gold tables | `workspace/nb_03_gold.Notebook` (`COLUMN_MAPPING_CONFS`) |
| Spark job rejected with HTTP 430 `TooManyRequestsForCapacity` | F4-size capacity has 8 Spark VCores (burst 16 on trial); parallel notebooks exceed it | Run notebooks in sequence (`pl_daily`), use `pool_small` (max 3 nodes), `run_pipeline = False` in `nb_90_tests` for quick checks | [`limits.md`](limits.md#9-spark); observed live, no code change |
| `nb_05_security_sync` cannot resolve UPNs to object ids | `notebookutils.credentials.getToken` does not return a usable Microsoft Graph token in this setup | Use Terraform (`infra/governance` resolves object ids with `azuread`) or `apply_roles.py`; keep `nb_05` on `dry_run = True` | observed live; `nb_05` still calls Graph, not fixed in code |
| `InvalidRLSPredicate` on OneLake security | OneLake RLS rejects `>`, `<`, `>=`, `<=` on strings, `LIKE` and bare `FALSE` | Expand `BT` and `CP` to `IN` lists from `dimension_values.json`; empty match → `(col IS NULL AND col IS NOT NULL)` | commit `fix: render OneLake RLS BT and empty matches as IN lists accepted by the API`; [`governance.md`](governance.md#operator-mapping) |
| GitHub OIDC login fails: no federated identity matches the token subject | The GitHub token subject uses immutable ids `repo:owner@<ownerId>/repo@<repoId>:...` | Add federated credentials for both subject forms (`github_repo` and `github_repo_immutable`) | `infra/bootstrap/apps.tf` (`github_subjects`) |
| Azure SQL create fails with `ProvisioningDisabled` | Free-trial subscriptions cannot create SQL in `germanywestcentral`, `westeurope`, `northeurope` | SQL server in `swedencentral` (`sql_location`); allowed-locations policy includes it | `infra/azure/README.md`, `infra/azure/variables.tf` |
| PySpark tests do not start in CI | PySpark 3.5 needs Java 17 and Python ≤ 3.12 | `uv run --python 3.12` and a Java 17 setup step | commits `ci: pin Python 3.12 ...`, `ci: run PySpark tests on Java 17`; `ci.yml`, `pr.yml` |
| Mirroring does not start or replicates nothing | The SQL server's managed identity needs write permission on the mirrored database, in addition to the workspace identity grants | Give the SQL server's system-assigned identity the `Contributor` role on the workspace, then `scripts/start-mirroring.sh start` | `fabric_workspace_role_assignment.sql_server_identity` in `infra/azure/fabric_links.tf` |
| `fabric_connection` apply fails on test connection | `SQL` and `AzureDataLakeStorage` connections do not support `skip_test_connection`; Fabric tests the connection at creation | Create the SQL user for the workspace identity (`grant_fabric.sql`) before the connection; two-phase apply with `-target` | `infra/azure/README.md`, commit `fix: drop unsupported skip_test_connection ...` |
| Mirror push to ADO fails | ADO `main` has commits that GitHub does not have | Bring them to GitHub through a PR; never force-push | `.github/workflows/mirror-ado.yml` |
| Reflex items fail to deploy | The service rejects the Activator definition from Git | `Reflex` is not in `ITEM_TYPES`; create the rules in the UI | `deploy/deploy.py`, commit `fix: make dev deploy and pipeline run on live Fabric` |
| Warehouse load fails on an object bound to the security policy | `sec.fn_scope` is schema-bound to the tables | `01_load.sql` drops the policy and function first; rerun `03_rls.sql` | `workspace/warehouse/01_load.sql` |
| GraphQL API publish fails: `Could not find metadata for dbo.V_SALES_AGG` | A new workspace has the warehouse item but no views yet | Deploy in three steps: publish without `GraphQLApi`, run `ops/seed_env.py`, publish all | `ops/seed_env.py`, `.github/workflows/deploy.yml` |
| UDF publish fails with `ItemOwnerValidationFailure` | The item was created by another identity (a user), the service principal cannot overwrite it | Delete the item once and let the pipeline create it | observed in prod, December 2026 |
| `CREATE SCHEMA` in `sqldb_app` fails: `Principal ... could not be resolved` | Without `AUTHORIZATION` the caller becomes owner; the Fabric SQL database cannot resolve a service principal in Entra | `CREATE SCHEMA ... AUTHORIZATION dbo` | `tests/integration/sqldb/test_app.sql` |
| Column `DENY` is missing in `sys.database_permissions` | An object-level `DENY` on the same view replaces the column rows | The assertion treats an object-level `DENY` as covering every column | `tests/integration/warehouse/cls_and_ddm_deployed.sql` |
| `sempy` `evaluate_measure` returns 403 in CI | The `internalMetrics` endpoint needs a user identity | `nb_90_tests` skips this check under a service principal; the DAX totals check still runs | `workspace/nb_90_tests.Notebook` |
| `git/updateFromGit` returns HTTP 500 for `ws-novademo-ado` | Fabric returns no item detail; the repo has item types that the Git sync does not support | Open; deploy this workspace with `fabric-cicd` from the ADO pipeline | ADO build `fabric-lab-deploy` |

## 5. Known gaps

The lab accepts these risks. A production setup closes them.

| Gap | Risk | Production fix |
|---|---|---|
| One service principal is Admin on dev, test and prod; the `main` OIDC subject can deploy prod | A change on `main` reaches prod without a person | One identity per stage; prod subject only for the `prod` environment with a required reviewer (needs a public repo or GitHub Pro) |
| `g-dq-stewards` is a workspace Contributor | Workspace roles bypass warehouse RLS and CLS | Give data readers only item-level `Read` / `ReadData` |
| Overlapping `DENY` rows from several groups | A user in two groups loses a column that one group may see | Generate grants per user from the effective KPI set, or use views per persona |
| Azure SQL firewall rule `AllowAllWindowsAzureIps` | Every Azure tenant can reach the server endpoint (login still needs Entra) | Private endpoint or a managed VNet for Fabric |
| `nb_05_security_sync` cannot get a Graph token | OneLake roles are not synced from the notebook | Terraform `infra/governance` owns the roles |

## 6. Backlog

Source: the code review of 2026-12-12 (MEDIUM and LOW findings that still hold at commit `1a3998d`) plus planned improvements. Each row names the file to change. Section 5 lists risks the lab accepts on purpose; this list is work to do.

| Item | Severity | Risk | Fix | Where |
|---|---|---|---|---|
| `sm_sales` role gives DQ stewards every company | MEDIUM | A steward with Viewer or Build sees DQ KPIs of all companies; the warehouse limits stewards to their companies | Reuse the `sales` company-code filter for `dq_kpi[company_code]`; keep the group check as an extra condition | `workspace/sm_sales.SemanticModel/definition/roles/dynamic_scope.tmdl`, `workspace/warehouse/03_rls.sql` |
| Auth tables readable by every reader | MEDIUM | `TR_AUTH_PERMISSIONS*` and `user_directory` expose all users' rows and UPNs through DAX, XMLA and the SQL endpoint; `isHidden` only hides them in the field list | Filter each auth table in the role to the current user; `DENY SELECT ON SCHEMA::sec` to the reader groups | `workspace/sm_sales.SemanticModel/definition/roles/dynamic_scope.tmdl`, `workspace/warehouse/05_cls_factview_generated.sql` |
| `customer_id` masking bypassed | MEDIUM | The dbt mart and the OneLake roles return full customer numbers to `g-sales-*`; only `dbo.sales` is masked | Mask `fct_sales.customer_id` in a post-hook; drop `customer_id` from the base columns of non-controlling roles | `workspace/warehouse/04_ddm.sql`, `dbt/models/marts/fct_sales.sql`, `infra/governance/modules/onelake_roles/variables.tf` |
| OneLake role module accepts any operator | MEDIUM | `NE`, `GT` and others are treated as `CP` and give the inverse rule; `+` acts as a wildcard, unlike `lib/novademo_lib/scope.py` | Add a `validation` on `var.permissions` for `EQ`, `BT`, `CP`; escape `+` | `infra/governance/modules/onelake_roles/main.tf`, `infra/governance/modules/onelake_roles/variables.tf` |
| Unpublish removes user-made items | MEDIUM | `unpublish_all_orphan_items` deletes any test or prod item that is not in git, including reports built by users | Pass `item_name_exclude_regex` so only lab-owned name prefixes are removed, or unpublish in test only | `deploy/deploy.py` |
| Deploy tools not pinned | MEDIUM | `fabric-cicd`, `azure-identity` and `dbt-fabric>=1.12,<2` float; `deploy.py` reads `PublishError.errors` internals | Pin exact versions or add a lock file; update through a PR (see the pin item below) | `deploy/requirements.txt`, `pipelines/deploy.yml`, `.github/workflows/dbt.yml`, `pipelines/dbt.yml` |
| Unit tests cover a copy of the notebook logic | MEDIUM | `nb_02` and `nb_03` do not import `novademo_lib`; an edit in the notebook keeps tests green and can change gold numbers | Attach `novademo_lib` through `env_spark` and import it in the notebooks, or test that notebook cells equal the library source | `workspace/nb_02_silver.Notebook/notebook-content.py`, `workspace/nb_03_gold.Notebook/notebook-content.py`, `tests/unit` |
| No guard for generated security SQL | MEDIUM | A CSV PR that skips `gen_grants.py` deploys stale `GRANT` and `DENY`; no parity test for the dbt scope function | Assert `build_sql(data/)` equals `05_cls_factview_generated.sql`; render the dbt scope function in CI and test it on the same fixture | `tests/sql`, `workspace/warehouse/05_cls_factview_generated.sql`, `dbt/macros/governance/apply_scope_security.sql` |
| Seed hides errors; SQL DB schema never migrates | MEDIUM | `gold_row_count` returns 0 on any exception, so prod can re-run the pipeline; `apply_sqldb_project` skips a file when the object exists, so column changes never apply | Catch only the "invalid object name" error; publish `sqldb_app` with SqlPackage or fail on a changed definition | `ops/seed_env.py` |
| No `prevent_destroy` on stateful items | MEDIUM | Removing a stage from `var.stages` or renaming a lakehouse key destroys workspace items and data | Add `lifecycle { prevent_destroy = true }` to workspaces, lakehouses, warehouse and SQL database, at least for `prod` | `infra/fabric/items.tf`, `infra/fabric/workspaces.tf` |
| ADO deploy differs from GitHub; tools fetched without checks | MEDIUM | ADO `seed_env.py` lacks `libltdl7` and fails on a clean image; `curl \| sh` for uv and an unchecked Terraform zip | Install `libltdl7` in `setup-tools.yml`; pin the uv installer version; verify the Terraform `SHA256SUMS` | `pipelines/setup-tools.yml`, `pipelines/deploy.yml` |
| Tenant domain with a personal handle in sample data | MEDIUM | The domain sits in the public history and in the CSVs and tests; `infra/devops/README.md` names the owner UPN prefix | Replace the domain with a neutral placeholder that `datagen` substitutes at load time; remove the UPN prefix from the README | `data/user_directory.csv`, `data/users.csv`, `infra/bootstrap/testdata/users.csv`, `datagen/generate.py`, `infra/devops/README.md` |
| `430` matched as a substring | LOW | Any failure text with `430` (an id, a count) counts as "Spark busy" and re-runs the pipeline up to 3 times | Match `TooManyRequestsForCapacity` or the status code field only | `ops/seed_env.py` |
| Cooldown wait has no upper limit | LOW | A server value of hours blocks the runner until the job times out | Cap the wait (for example 300 s) and fail above it | `deploy/deploy.py` |
| SQL assertions read only the last result set | LOW | A file with two `SELECT`s passes when only the first one returns failure rows | Collect the rows of every result set | `tests/integration/run_sql_assertions.py` |
| Items not deployed or not used | LOW | `kqldash_ops`, `da_sales`, `af_orchestration` are not in `ITEM_TYPES`; `workspace/airflow/dags` and `v_approved_usergroups` have no consumer outside tests | Delete them, or list them as manual and test that each item folder type is deployed or excluded | `deploy/deploy.py`, `workspace/airflow`, `workspace/sqldb_app.SQLDatabase/app/Views/v_approved_usergroups.sql` |
| Copy job loads every CSV into one table | LOW | `*.csv` with `Append` adds duplicates into `landing_sales` on each run; nothing reads the table | Set `wildcardFileName` to `sales.csv` and `Overwrite`, or delete the job | `workspace/cj_landing_copy.CopyJob/copyjob-content.json` |
| `ops/out/` not ignored | LOW | The scan output with user e-mail addresses can be committed by `git add -A` | Add `ops/out/` to `.gitignore` | `.gitignore`, `ops/scan.py` |
| CI checks Terraform for 2 of 6 stacks; `tflint` never fails | LOW | Errors in `release`, `governance`, `azure`, `devops` reach apply | Add all six stacks to the matrix; remove `continue-on-error` from `tflint` | `.github/workflows/ci.yml`, `pipelines/ci.yml` |
| Stewards get no workspace role in test and prod | LOW | `usergroups_with_workspace_role` always skips `g-dq-stewards`, but `infra/fabric` assigns it in `dev` only | Derive the skip list from the `infra/fabric` outputs for the same stage | `infra/governance/variables.tf`, `infra/fabric/roles.tf` |
| DAX edge cases in `dynamic_scope` | LOW | `LOOKUPVALUE` fails when one UPN has two `user_id`s; DAX `CP` supports one trailing `*` only (SQL matches more) | Use `CALCULATETABLE(VALUES(...))` with `IN`; document or extend `CP` | `workspace/sm_sales.SemanticModel/definition/roles/dynamic_scope.tmdl` |
| `request_access` UDF input and cleanup | LOW | `usergroup` is free text; the connection stays open on an exception | Validate against `TR_AUTH_PERMISSIONS_FACT_VIEW.Usergroup`; use `try/finally` | `workspace/udf_access_request.UserDataFunction/function_app.py` |
| Deployment pipeline binds prod | LOW | A "Deploy" click in the Fabric UI copies dev items to prod without `deploy/parameter.yml` and without the seed order | Remove the prod stage binding, or document that `dp-novademo` is never used for prod | `infra/release/main.tf`, [`cicd.md`](cicd.md#1-three-deployment-mechanisms) |
| One identity per stage | HIGH | One service principal is Admin on dev, test and prod; the prod OIDC subject is not tied to the `prod` environment | One app and credential per stage; prod subject only for the `prod` environment with a required reviewer | `infra/bootstrap/apps.tf`, `infra/fabric/roles.tf`, `.github/workflows/deploy.yml` |
| OneLake roles in test and prod | MEDIUM | `infra/governance` runs for one `stage` (default `dev`); test and prod depend on `nb_05`, which cannot get a Graph token | Run `infra/governance` per stage (one state per stage) and keep `nb_05` on `dry_run` | `infra/governance/variables.tf`, `infra/governance/locals.tf`, `workspace/nb_05_security_sync.Notebook/notebook-content.py` |
| `updateFromGit` HTTP 500 on `ws-novademo-ado` | MEDIUM | The ADO workspace cannot sync from Git; Fabric returns no item detail | Bisect: bind with a copy of the repo and add item folders in halves until the call fails; then exclude or fix that item type | `infra/devops/fabric_git.tf`, `pipelines/deploy.yml` |
| Interactive architecture page not published | LOW | The clickable diagram works only from a local clone or the raw SVG | Publish `docs/diagrams` with GitHub Pages from a workflow | `README.md`, `docs/diagrams/architecture.svg` |
| `fabric-cicd` version not pinned | MEDIUM | A new release can change publish or unpublish behaviour in prod; `deploy.py` relies on `PublishError` internals | Pin `fabric-cicd==<tested version>` in the requirements and in both pipeline files; bump in a PR with a test run | `deploy/requirements.txt`, `pipelines/deploy.yml`, `deploy/deploy.py` |

Capacity, API and item limits with sources: [`limits.md`](limits.md).
