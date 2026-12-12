# fabric-lab

[![ci](https://github.com/aglivin/fabric-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/aglivin/fabric-lab/actions/workflows/ci.yml)
[![pr](https://github.com/aglivin/fabric-lab/actions/workflows/pr.yml/badge.svg)](https://github.com/aglivin/fabric-lab/actions/workflows/pr.yml)
[![deploy](https://github.com/aglivin/fabric-lab/actions/workflows/deploy.yml/badge.svg)](https://github.com/aglivin/fabric-lab/actions/workflows/deploy.yml)
![Microsoft Fabric](https://img.shields.io/badge/Microsoft%20Fabric-F%20%2F%20trial%20capacity-117865)
![Terraform](https://img.shields.io/badge/Terraform-microsoft%2Ffabric%20~%3E%201.16-7B42BC?logo=terraform&logoColor=white)
![fabric-cicd](https://img.shields.io/badge/fabric--cicd-dev%E2%86%92test%E2%86%92prod-0078D4)
![dbt](https://img.shields.io/badge/dbt-fabric%20adapter-FF694B?logo=dbt&logoColor=white)
![Azure DevOps](https://img.shields.io/badge/Azure%20DevOps-mirror%20%2B%20pipelines-0078D7?logo=azuredevops&logoColor=white)

A Microsoft Fabric lab that covers most Fabric workloads end to end, all as code. Synthetic sales and data-quality data flows through a bronze, silver and gold medallion into a Warehouse, a Direct Lake semantic model and reports. Access is dynamic: three SAP Datasphere-style authorisation tables drive Warehouse RLS, CLS and masking, semantic model RLS and OneLake security roles. Terraform builds the tenant objects, `fabric-cicd` deploys the items from dev to test to prod, and the same CI/CD runs on GitHub Actions and on Azure DevOps. All data is synthetic.

## Start here

**[Open the interactive tour](https://aglivin.github.io/fabric-lab/)**: 13 short steps from Terraform to production, with a live example and links to the code. English and Russian.

## Architecture

[![Animated platform architecture: sources, OneLake, serving, governance, real-time, orchestration and CI/CD lanes](docs/diagrams/architecture.svg)](docs/diagrams/architecture.svg?raw=true)

The dots show the direction of data flow. Open the [interactive diagrams](https://aglivin.github.io/fabric-lab/diagrams.html) and click a box to open its code; hover a box to see its role.
Static version with the same links: [`docs/architecture-platform.drawio.svg`](docs/architecture-platform.drawio.svg?raw=true).
Editable source: [`docs/architecture.drawio`](docs/architecture.drawio), generated from [`docs/architecture.json`](docs/architecture.json). Details: [`docs/architecture.md`](docs/architecture.md).

[Fabric features](#fabric-features-covered) · [Workspaces](#workspaces) · [Quick start](#quick-start) · [Repository layout](#repository-layout) · [Testing](#testing) · [CI/CD](#cicd) · [Known limits](#known-limits) · [Documentation](#documentation)

## Diagrams

Open an image to see it full size; boxes link to the code, dots show the data flow.

| Diagram | Caption | Doc |
|---|---|---|
| [![Architecture diagram](docs/diagrams/architecture.svg)](docs/diagrams/architecture.svg?raw=true) | Platform from sources to reports, governance, orchestration and CI/CD | [`docs/architecture.md`](docs/architecture.md) |
| [![Real-time diagram](docs/diagrams/realtime.svg)](docs/diagrams/realtime.svg?raw=true) | Orders from the producer through Eventstream and Eventhouse to the dashboard | [`docs/architecture.md`](docs/architecture.md#real-time-path) |
| [![Terraform diagram](docs/diagrams/terraform.svg)](docs/diagrams/terraform.svg?raw=true) | Terraform stacks in apply order and what each creates | [`docs/terraform.md`](docs/terraform.md) |
| [![Governance diagram](docs/diagrams/governance.svg)](docs/diagrams/governance.svg?raw=true) | Auth tables to query-time and deploy-time access | [`docs/governance.md`](docs/governance.md) |
| [![Environments diagram](docs/diagrams/environments.svg)](docs/diagrams/environments.svg?raw=true) | Dev, test, prod and ado workspaces and who writes each | [`docs/architecture.md`](docs/architecture.md#environments-and-workspaces) |
| [![dbt diagram](docs/diagrams/dbt.svg)](docs/diagrams/dbt.svg?raw=true) | dbt layers, governance hooks and targets per stage | [`docs/dbt.md`](docs/dbt.md) |

## Fabric features covered

| Feature | Item | Path |
|---|---|---|
| Lakehouse with schemas (medallion) | `lh_bronze`, `lh_silver`, `lh_gold` | [`infra/fabric/items.tf`](infra/fabric/items.tf) |
| Spark notebooks | `nb_01_bronze_ingest` … `nb_08_api_fabric_admin` | [`workspace/`](workspace) |
| Materialized lake view with a constraint | `lh_gold.dbo.mlv_sales_by_company` | [`workspace/nb_03_gold.Notebook`](workspace/nb_03_gold.Notebook) |
| Spark job definition | `sjd_optimize` | [`workspace/sjd_optimize.SparkJobDefinition`](workspace/sjd_optimize.SparkJobDefinition) |
| Environment and custom Spark pool | `env_spark`, `pool_small` | [`infra/fabric/items.tf`](infra/fabric/items.tf) |
| Variable Library | `vl_settings` (value sets test, prod) | [`workspace/vl_settings.VariableLibrary`](workspace/vl_settings.VariableLibrary) |
| Warehouse with RLS, CLS, DDM | `wh_gold` | [`workspace/warehouse`](workspace/warehouse) |
| Data pipelines | `pl_daily`, `pl_api_weather` | [`workspace/pl_daily.DataPipeline`](workspace/pl_daily.DataPipeline) |
| Dataflow Gen2 | `df_calendar` | [`workspace/df_calendar.Dataflow`](workspace/df_calendar.Dataflow) |
| Copy job | `cj_landing_copy` | [`workspace/cj_landing_copy.CopyJob`](workspace/cj_landing_copy.CopyJob) |
| OneLake shortcuts | `lh_silver/Tables/dbo/sales_bronze`, `lh_bronze/Files/external` (ADLS Gen2) | [`infra/release/main.tf`](infra/release/main.tf), [`infra/azure/fabric_links.tf`](infra/azure/fabric_links.tf) |
| Mirroring (Azure SQL Database) | `md_sqldb_fabric_lab` | [`infra/azure/fabric_links.tf`](infra/azure/fabric_links.tf) |
| Eventstream | `es_orders`, `es_orders_rt` | [`workspace/es_orders_rt.Eventstream`](workspace/es_orders_rt.Eventstream) |
| Eventhouse, KQL database, update policy, materialized views | `eh_telemetry`, `kqldb_telemetry` | [`workspace/kql`](workspace/kql) |
| Real-Time Dashboard | `kqldash_ops` | [`workspace/kqldash_ops.KQLDashboard`](workspace/kqldash_ops.KQLDashboard) |
| Activator (Reflex) | `act_orders_spike`, `act_dq_alert` | [`workspace/act_orders_spike.Reflex`](workspace/act_orders_spike.Reflex) |
| SQL database (SQL project) | `sqldb_app` | [`workspace/sqldb_app.SQLDatabase`](workspace/sqldb_app.SQLDatabase) |
| User data functions | `udf_access_request`, `udf_scope` | [`workspace/udf_access_request.UserDataFunction`](workspace/udf_access_request.UserDataFunction) |
| API for GraphQL | `gql_sales` | [`workspace/gql_sales.GraphQLApi`](workspace/gql_sales.GraphQLApi) |
| Data agent | `da_sales` | [`workspace/da_sales.DataAgent`](workspace/da_sales.DataAgent) |
| Semantic model, Direct Lake on OneLake, dynamic RLS | `sm_sales` | [`workspace/sm_sales.SemanticModel`](workspace/sm_sales.SemanticModel) |
| Power BI reports (PBIR) | `rpt_sales`, `rpt_dq` | [`workspace/rpt_sales.Report`](workspace/rpt_sales.Report) |
| ML experiment and model (MLflow) | `exp_sales_forecast`, `mdl_sales_forecast` | [`workspace/nb_06_ml_forecast.Notebook`](workspace/nb_06_ml_forecast.Notebook) |
| Apache Airflow job | `af_orchestration` | [`workspace/af_orchestration.ApacheAirflowJob`](workspace/af_orchestration.ApacheAirflowJob) |
| dbt on the Warehouse | `dbt/` (dbt-fabric) | [`dbt/`](dbt) |
| OneLake security (RLS + CLS roles) | roles on `lh_gold` | [`infra/governance`](infra/governance), [`workspace/nb_05_security_sync.Notebook`](workspace/nb_05_security_sync.Notebook) |
| Domain, tags, folders | `Sales & Quality`, `certified-source`, `pii`, `synthetic` | [`infra/fabric/domain.tf`](infra/fabric/domain.tf), [`infra/release/main.tf`](infra/release/main.tf) |
| Git integration | ado workspace (Azure Repos); dev workspace (GitHub) as code, connected only when `TF_VAR_github_pat` is set | [`infra/release/main.tf`](infra/release/main.tf), [`infra/devops/fabric_git.tf`](infra/devops/fabric_git.tf) |
| Deployment pipeline | `dp-fabriclab` (Development, Test, Production) | [`infra/release/main.tf`](infra/release/main.tf) |
| Workspace identity and connections | `conn-open-meteo-anon`, ADLS and SQL connections | [`infra/fabric/workspaces.tf`](infra/fabric/workspaces.tf), [`infra/azure/fabric_links.tf`](infra/azure/fabric_links.tf) |
| Admin and Scanner API | workspace inventory | [`ops/scan.py`](ops/scan.py), [`ops/monitoring.md`](ops/monitoring.md) |

## Workspaces

| Workspace | Why it exists | Who writes to it |
|---|---|---|
| `ws-fabriclab-dev` | Development in the Fabric UI | Developers; optional Git integration with GitHub |
| `ws-fabriclab-test` | Release candidate; integration tests must pass here before prod | Only `fabric-cicd`, identity `fabric-lab-cicd-test` |
| `ws-fabriclab-prod` | Production, behind an approval | Only `fabric-cicd`, identity `fabric-lab-cicd-prod` |
| `ws-fabriclab-ado` | Optional. Shows Git integration with Azure Repos; no data and no users | Git integration with the branch `fabric-git-sync` |

Dev, test and prod are the platform. The `ado` workspace is a demo: the Azure DevOps pipelines deploy to test and prod without it. Details: [`docs/architecture.md`](docs/architecture.md#environments-and-workspaces).

## Quick start

### Prerequisites

- A Microsoft Entra tenant where you can create users, groups and app registrations.
- A Fabric capacity. A trial works for most items. Terraform needs the capacity name.
- An Azure subscription only for `infra/azure` (free trial is enough; cost guard included).
- An Azure DevOps organisation connected to the tenant, only for `infra/devops`.
- Tools: Terraform ≥ 1.9, Azure CLI, Python 3.12 with `uv`, Java 17 for the PySpark tests.

### Bootstrap order of the Terraform stacks

State is local. Each stack reads the state of the stack before it (`terraform_remote_state`). Apply them in this order:

| # | Stack | Creates | Sign-in |
|---|---|---|---|
| 1 | [`infra/bootstrap`](infra/bootstrap) | App `fabric-terraform-user` (`api://fabric_terraform_provider`), CI/CD apps `fabric-lab-cicd` (dev and mirror), `fabric-lab-cicd-test` and `fabric-lab-cicd-prod` with GitHub OIDC credentials, groups `g-*`, test users from `data/users.csv` | `az login --tenant <tenant-id> --allow-no-subscriptions` |
| 2 | [`infra/fabric`](infra/fabric) | Workspaces dev, test, prod, ado (workspace identity on), roles, domain, lakehouses, warehouse, eventhouse, KQL database, SQL database, environment, pool, variable library, Open-Meteo connection | `az login ... --scope api://fabric_terraform_provider/.default` |
| 3 | [`infra/release`](infra/release) | Deployment pipeline, folders, OneLake shortcut, tags, optional GitHub Git integration (`TF_VAR_github_pat`) | same |
| 4 | [`infra/governance`](infra/governance) | `gov-*` Entra groups and OneLake security roles from the auth tables, Viewer roles for FactView groups | same |
| 5 | [`infra/azure`](infra/azure) | Budget and policies, ADLS Gen2, free Azure SQL Database, Fabric connections, shortcut, mirrored database | `az login` with a subscription |
| 6 | [`infra/devops`](infra/devops) | ADO project, repo, policies, one WIF service connection per stage, environments, variable groups, pipelines, Fabric Git integration | same as 2 |

Between steps 1 and 2, turn on the tenant setting *Service principals can use Fabric APIs* for the group `sg-fabric-api-principals`.
`infra/devops` has two phases. Phase 1 creates the service connections; then re-apply `infra/bootstrap` so it adds the ADO federated credentials; then run phase 2 with `-var repo_seeded=true`. Details: [`infra/devops/README.md`](infra/devops/README.md).

```sh
cd infra/bootstrap && terraform init && terraform apply
cd ../fabric && terraform init && terraform apply -var 'capacity_display_name=<capacity name>'
cd ../release && terraform init && terraform apply
cd ../governance && terraform init && terraform apply
```

A second `terraform plan` on each stack must show `No changes`.

### Deploy the items

```sh
uv run --with-requirements deploy/requirements.txt python deploy/deploy.py \
  --environment test --workspace-id <test workspace id> --repo-dir workspace
```

The deploy workflow does the same from `main`. Full runbook: [`docs/runbook.md`](docs/runbook.md).

## Repository layout

```text
.
├── data/                 synthetic CSVs: sales, DQ tables, auth tables, user directory, lab users
├── datagen/              generator of the synthetic data (fixed seed) and its tests
├── workspace/            Fabric items in Git format (one folder per item), deployed by fabric-cicd
│   ├── warehouse/        T-SQL for wh_gold: schemas, load, views, RLS, DDM, generated CLS
│   ├── kql/              KQL tables, update policy, materialized views
│   └── airflow/          extra Airflow DAG
├── dbt/                  dbt project on wh_gold (staging, security, intermediate, marts)
├── lib/                  fabriclab_lib: silver, gold and scope logic as a tested Python package
├── deploy/               deploy.py (fabric-cicd) and parameter.yml (ids per environment)
├── infra/
│   ├── bootstrap/        Entra apps, CI/CD service principal, groups, users
│   ├── fabric/           workspaces, roles, domain, item shells, connection
│   ├── release/          deployment pipeline, folders, shortcut, tags, GitHub Git integration
│   ├── governance/       gov-* groups and OneLake roles from the auth tables
│   ├── azure/            cost guard, ADLS Gen2, Azure SQL, Fabric connections, mirroring
│   └── devops/           Azure DevOps project, repo, pipelines, service connection
├── ops/                  upload, run an item, stream producer, scanner, source and monitoring notes
├── pipelines/            Azure DevOps YAML pipelines (ci, pr, deploy)
├── scripts/ado-agent/    self-hosted macOS agent for Azure DevOps
├── tests/                unit, sql, items, reports, deploy, cicd, sources, ops, governance, integration
├── .github/workflows/    ci, pr, deploy, integration, dbt, mirror-ado, pages
└── docs/                 architecture, governance, terraform, runbook, cicd, testing, limits
```

## Testing

| Level | Suite | Runs on |
|---|---|---|
| Python unit (local PySpark 3.5) | `tests/unit` | laptop, every PR |
| SQL logic of `sec.fn_scope` in DuckDB | `tests/sql` | laptop, every PR |
| Item format, PBIR, deploy parameters, PR completeness | `tests/items`, `tests/reports`, `tests/deploy`, `tests/cicd` | laptop, every PR |
| Governance: `terraform test` with mock providers, parity with `nb_05` | `tests/governance` | laptop, every PR |
| Warehouse and SQL database assertions | `tests/integration` | test workspace after deploy |
| In-Fabric tests incl. DAX via semantic link | `nb_90_tests` | Fabric UI, pipeline, CI |

```sh
uv run --python 3.12 --with-requirements deploy/requirements.txt --with pyyaml \
  --with "pyspark==3.5.*" --with chispa --with duckdb --with "pandas<3" --with jsonschema --with requests pytest -q
```

Details: [`docs/testing.md`](docs/testing.md).

## CI/CD

| Step | GitHub | Azure DevOps |
|---|---|---|
| PR checks | [`pr.yml`](.github/workflows/pr.yml) | [`pipelines/pr.yml`](pipelines/pr.yml) as build validation |
| Main CI | [`ci.yml`](.github/workflows/ci.yml), [`dbt.yml`](.github/workflows/dbt.yml) | [`pipelines/ci.yml`](pipelines/ci.yml) |
| Deploy test, then prod with approval | [`deploy.yml`](.github/workflows/deploy.yml) | [`pipelines/deploy.yml`](pipelines/deploy.yml) |
| Post-deploy tests | [`integration.yml`](.github/workflows/integration.yml) | not mirrored |
| Repo sync | [`mirror-ado.yml`](.github/workflows/mirror-ado.yml) pushes `main` and the branch `fabric-git-sync` to Azure Repos | receives the mirror |
| Auth | OIDC, one app per stage, no secret | workload identity federation, one service connection per stage, no secret |

Runs: [GitHub Actions](https://github.com/aglivin/fabric-lab/actions) · [Azure Pipelines](https://dev.azure.com/aglivin-fabric-lab/fabric-lab/_build). Design and rules: [`docs/cicd.md`](docs/cicd.md).

## Known limits

- Terraform does not cover the trial capacity itself, item definitions at scale, Warehouse SQL, item permissions or sensitivity labels. See [`docs/terraform.md`](docs/terraform.md).
- Activator (`Reflex`) items are excluded from `fabric-cicd` deploy: the service rejected the definition. They exist only as code.
- Data agent, Airflow job and KQL dashboard go to the dev workspace only: `python deploy/deploy.py --environment dev --workspace-id <dev id> --only-types ApacheAirflowJob DataAgent KQLDashboard --no-unpublish`.
- The Airflow job is published but was never run. Its DAG needs a connection with a client secret, and this lab stores no secrets. `pl_daily` does the same load without Airflow.
- Fabric has no dbt item in this lab: dbt runs in GitHub Actions and Azure Pipelines, and its result is the schemas `staging`, `intermediate`, `security` and `marts` in `wh_gold`.
- Fabric Git integration does not replace ids, so `ws-fabriclab-ado` gets only notebooks, the variable library, the dataflow and `pl_api_weather` ([`ops/git_sync_branch.sh`](ops/git_sync_branch.sh)).
- When the capacity is overloaded, Fabric rejects the import of `sm_sales` and the deploy stops there. Run it again when the capacity is free.
- OneLake security rejects range operators on string columns. `BT` rows are expanded to `IN` lists, see [`docs/governance.md`](docs/governance.md).
- Users in several OneLake roles with different column sets get query errors (five users in the current data).
- Capacity, Spark and API limits: [`docs/limits.md`](docs/limits.md). Live gotchas: [`docs/runbook.md`](docs/runbook.md#troubleshooting).

## Documentation

| Page | Content |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Layers, sources, real-time path, orchestration, environments and workspaces, CI/CD, identities |
| [`docs/governance.md`](docs/governance.md) | Auth tables, query-time vs deploy-time security, dynamic governance at scale, verified results |
| [`docs/dbt.md`](docs/dbt.md) | dbt project, targets, governance hooks, tests, CI job |
| [`docs/terraform.md`](docs/terraform.md) | What Terraform can manage in Fabric and what needs fabric-cicd, REST or UI |
| [`docs/runbook.md`](docs/runbook.md) | Deploy, tests, GitHub and ADO sync, troubleshooting |
| [`docs/cicd.md`](docs/cicd.md) | Deployment mechanisms, branching, parity, promotion, rollback |
| [`docs/testing.md`](docs/testing.md) | Test pyramid and how to write a test in Fabric |
| [`docs/limits.md`](docs/limits.md) | Fabric limits with sources |
| [`ops/api_sources.md`](ops/api_sources.md) | External and streaming sources |

## Decisions

- One promotion path to test and prod: `fabric-cicd`. The deployment pipeline stays as a comparison tool.
- Terraform owns tenant objects and item shells. It does not own item content.
- Query-time security is the default for business-owned auth tables. Deploy-time OneLake roles cover every engine that reads OneLake.
- No secrets in pipelines: GitHub OIDC and ADO workload identity federation on one app registration.

## Author and license

Created by Andrei Glivinschi ([@aglivin](https://github.com/aglivin)). The code and the documentation are open under the [MIT License](LICENSE): you can use and change them, but the copyright notice with the author name must stay in every copy.
