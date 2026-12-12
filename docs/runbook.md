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

- `deploy.py` publishes the types in `ITEM_TYPES` and then removes orphan items (`unpublish_all_orphan_items`) whose name has a lab prefix such as `nb_` or `rpt_`; see [`cicd.md`](cicd.md).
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
uv run --with-requirements ops/requirements.txt python tests/integration/run_sql_assertions.py \
  --server <warehouse SQL endpoint> --database wh_gold \
  --assertions tests/integration/warehouse --junit reports/warehouse.xml

uv run --with-requirements ops/requirements.txt python tests/integration/run_sql_assertions.py \
  --server <sqldb server>,1433 --database <sqldb database> \
  --setup tests/integration/sqldb/test_app.sql --assertions tests/integration/sqldb/run_tests.sql

python ops/run_item.py notebook nb_90_tests --workspace ws-fabriclab-test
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
    ADO --> WS["ws-fabriclab-ado<br/>Fabric Git integration"]
```

- GitHub is the source of truth. `mirror-ado.yml` runs on every push to `main`. It signs in with OIDC as `fabric-lab-cicd`, gets an Azure DevOps token (`499b84ac-1321-427f-aa17-267ca6975798`) and pushes `$GITHUB_SHA` to `refs/heads/main` of the ADO repo.
- The push is not forced. If ADO `main` has its own commits, the job fails. Fix: merge the ADO commits into GitHub through a PR, or reset ADO `main` on purpose.
- The service principal is an ADO user (Basic) with `PolicyExempt` on the repo, so the mirror push passes the branch policies (`infra/devops/repo.tf`).
- First seed (one time): push all branches and tags with an Entra token, see [`infra/devops/README.md`](../infra/devops/README.md).
- Commits made from the Fabric UI in `ws-fabriclab-ado` land in ADO only. Bring them to GitHub with a PR, or the next mirror push fails.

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
| `git/updateFromGit` returns HTTP 500 for `ws-fabriclab-ado` | Fabric returns no item detail; the repo has item types that the Git sync does not support | Open; deploy this workspace with `fabric-cicd` from the ADO pipeline | ADO build `fabric-lab-deploy` |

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

Open work after the code review of 2026-12-12. Each row names the file to change. Section 5 lists risks the lab accepts on purpose.

| Item | Severity | Risk | Fix | Where |
|---|---|---|---|---|
| Tenant domain with a personal handle in sample data | MEDIUM | The domain sits in the public history and in the CSVs and tests | Replace the domain with a neutral placeholder that `datagen` substitutes at load time | `data/user_directory.csv`, `data/users.csv`, `infra/bootstrap/testdata/users.csv`, `datagen/generate.py` |
| One identity per stage | HIGH | One service principal is Admin on dev, test and prod; the prod OIDC subject is not tied to the `prod` environment | One app and credential per stage; prod subject only for the `prod` environment with a required reviewer | `infra/bootstrap/apps.tf`, `infra/fabric/roles.tf`, `.github/workflows/deploy.yml` |
| OneLake roles in test and prod | MEDIUM | The code supports every stage, but only dev is applied; test and prod depend on `nb_05`, which cannot get a Graph token | Apply `infra/governance` in the `test` Terraform workspace, check one reader, then apply `prod` | `infra/governance/README.md` |
| `updateFromGit` HTTP 500 on `ws-fabriclab-ado` | MEDIUM | The ADO workspace cannot sync from Git; Fabric returns no item detail | Bisect: bind with a copy of the repo and add item folders in halves until the call fails; then exclude or fix that item type | `infra/devops/fabric_git.tf`, `pipelines/deploy.yml` |
| Interactive architecture page not published | LOW | The clickable diagram works only from a local clone or the raw SVG | Publish `docs/diagrams` with GitHub Pages from a workflow | `README.md`, `docs/diagrams/architecture.svg` |
| Unpublish matches by name | LOW | A user item with a lab-style name, for example `rpt_finance`, is still removed | Keep a list of published item ids and remove only those | `deploy/deploy.py` |
| Identity of the UDF connections | LOW | Reader groups have `DENY` on `sec`; if `udf_scope` and `udf_access_request` connect as the caller, they fail for readers (they never return more rows) | Call both as a test reader; if they fail, read the scope through a view with ownership chaining | `workspace/udf_scope.UserDataFunction`, `workspace/udf_access_request.UserDataFunction` |

Capacity, API and item limits with sources: [`limits.md`](limits.md).
