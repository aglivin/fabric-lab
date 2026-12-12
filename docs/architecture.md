# Architecture

The lab runs one platform in three Fabric workspaces (`ws-fabriclab-dev`, `-test`, `-prod`) on one capacity, plus a fourth workspace `ws-fabriclab-ado` bound to Azure Repos. All four workspaces have a system-assigned workspace identity and belong to the domain `Sales & Quality` (`infra/fabric`).

[![Platform architecture](architecture-platform.drawio.svg)](architecture-platform.drawio.svg?raw=true)

Click the diagram, every box opens its code. Open it full size first, then click a box.
Editable source: [`architecture.drawio`](architecture.drawio), generated from [`architecture.json`](architecture.json) with the house-style generator. Hand edits in draw.io are lost on the next generation: change the JSON.

## Clickable flow

GitHub renders the `click` lines below as links (each node opens its folder or file).

```mermaid
flowchart LR
    CSV["CSV landing<br/>data/*.csv"] --> BR["lh_bronze"]
    API["REST APIs<br/>ECB, Open-Meteo"] --> BR
    FAPI["Fabric REST API"] --> BR
    SQL["Azure SQL DB<br/>mirrored"] -.-> BR
    ADLS["ADLS Gen2<br/>shortcut"] -.-> BR
    BR --> SV["lh_silver"] --> GD["lh_gold"] --> WH["wh_gold<br/>RLS, CLS, DDM"]
    GD --> SM["sm_sales<br/>Direct Lake"] --> RPT["rpt_sales, rpt_dq"]
    WH --> DBT["dbt marts"]
    STR["stream_producer.py"] --> ES["es_orders_rt"] --> EH["eh_telemetry<br/>kqldb_telemetry"] --> KD["kqldash_ops"]
    EH --> ACT["act_orders_spike"]
    AUTH["TR_AUTH_* tables<br/>user_directory"] --> WH
    AUTH --> SM
    AUTH --> GOV["infra/governance<br/>gov-* groups, OneLake roles"] --> GD
    PL["pl_daily"] -.-> BR
    AF["af_orchestration<br/>Airflow"] -.-> PL
    AF -.-> DBT
    GH["GitHub Actions"] --> DEP["deploy.py<br/>fabric-cicd"] --> TEST["ws test"] --> PROD["ws prod"]
    GH --> MIR["mirror-ado.yml"] --> ADO["Azure Repos<br/>Azure Pipelines"]
    TF["Terraform stacks"] -.-> TEST
    click CSV "https://github.com/aglivin/fabric-lab/tree/main/data"
    click API "https://github.com/aglivin/fabric-lab/blob/main/ops/api_sources.md"
    click FAPI "https://github.com/aglivin/fabric-lab/tree/main/workspace/nb_08_api_fabric_admin.Notebook"
    click SQL "https://github.com/aglivin/fabric-lab/blob/main/infra/azure/fabric_links.tf"
    click ADLS "https://github.com/aglivin/fabric-lab/blob/main/infra/azure/storage.tf"
    click BR "https://github.com/aglivin/fabric-lab/tree/main/workspace/nb_01_bronze_ingest.Notebook"
    click SV "https://github.com/aglivin/fabric-lab/tree/main/workspace/nb_02_silver.Notebook"
    click GD "https://github.com/aglivin/fabric-lab/tree/main/workspace/nb_03_gold.Notebook"
    click WH "https://github.com/aglivin/fabric-lab/tree/main/workspace/warehouse"
    click SM "https://github.com/aglivin/fabric-lab/tree/main/workspace/sm_sales.SemanticModel"
    click RPT "https://github.com/aglivin/fabric-lab/tree/main/workspace/rpt_sales.Report"
    click DBT "https://github.com/aglivin/fabric-lab/tree/main/dbt"
    click STR "https://github.com/aglivin/fabric-lab/blob/main/ops/stream_producer.py"
    click ES "https://github.com/aglivin/fabric-lab/tree/main/workspace/es_orders_rt.Eventstream"
    click EH "https://github.com/aglivin/fabric-lab/tree/main/workspace/kql"
    click KD "https://github.com/aglivin/fabric-lab/tree/main/workspace/kqldash_ops.KQLDashboard"
    click ACT "https://github.com/aglivin/fabric-lab/tree/main/workspace/act_orders_spike.Reflex"
    click AUTH "https://github.com/aglivin/fabric-lab/tree/main/data"
    click GOV "https://github.com/aglivin/fabric-lab/tree/main/infra/governance"
    click PL "https://github.com/aglivin/fabric-lab/tree/main/workspace/pl_daily.DataPipeline"
    click AF "https://github.com/aglivin/fabric-lab/tree/main/workspace/af_orchestration.ApacheAirflowJob"
    click GH "https://github.com/aglivin/fabric-lab/actions"
    click DEP "https://github.com/aglivin/fabric-lab/blob/main/deploy/deploy.py"
    click TEST "https://github.com/aglivin/fabric-lab/blob/main/.github/workflows/deploy.yml"
    click PROD "https://github.com/aglivin/fabric-lab/blob/main/.github/workflows/deploy.yml"
    click MIR "https://github.com/aglivin/fabric-lab/blob/main/.github/workflows/mirror-ado.yml"
    click ADO "https://dev.azure.com/aglivin-fabric-lab/fabric-lab/_build"
    click TF "https://github.com/aglivin/fabric-lab/tree/main/infra"
    classDef raw fill:#f5e6d3,stroke:#92400e,color:#111827
    classDef silver fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef biz fill:#e5e7eb,stroke:#4b5563,color:#111827
    classDef gold fill:#fde68a,stroke:#b45309,color:#111827
    classDef check fill:#fef9c3,stroke:#ca8a04,color:#111827
    classDef orch fill:#e0e7ff,stroke:#4f46e5,color:#111827
    classDef ci fill:#f3f4f6,stroke:#111827,color:#111827
    class BR,ES raw
    class SV,EH silver
    class GD biz
    class WH,SM,RPT,DBT,KD gold
    class AUTH,GOV,ACT check
    class PL,AF orch
    class GH,DEP,TEST,PROD,MIR,ADO,TF ci
```

## Medallion layers

| Layer | Item | Written by | Content |
|---|---|---|---|
| Bronze | `lh_bronze` | `nb_01_bronze_ingest`, `nb_07_api_fx_rates`, `nb_07_api_weather_load`, `nb_08_api_fabric_admin`, `cj_landing_copy` | CSV landing tables (`sales`, DQ tables, auth tables, `user_directory`), `fx_rates`, `weather_daily`, `audit_*`; `Files/external` shortcut to ADLS Gen2 |
| Silver | `lh_silver` | `nb_02_silver` | Typed, NULL-key-free, deduplicated tables; OneLake shortcut `dbo/sales_bronze` to bronze (`infra/release`) |
| Gold | `lh_gold` | `nb_03_gold`, `nb_04_dq_checks`, `nb_06_ml_forecast` | `sales`, `sales_agg`, `dq_result`, `dq_kpi`, copies of the auth tables, materialized lake view `mlv_sales_by_company`, `sales_forecast`; V-Order on |
| Serving | `wh_gold` | `workspace/warehouse/*.sql`, `dbt/` | Tables loaded from `lh_gold`, views `V_SALES`, `V_SALES_AGG`, `V_DQ_RESULT`, `V_DQ_KPI`, schema `sec` with RLS, CLS and masking |
| Semantic | `sm_sales` | `fabric-cicd` | Direct Lake on OneLake over `lh_gold` (`AzureStorage.DataLake` expression), role `dynamic_scope` |
| Reports | `rpt_sales`, `rpt_dq` | `fabric-cicd` | PBIR reports; `rpt_sales` has a `security_check` page |

Notebooks read lakehouse names from the Variable Library `vl_settings` (`notebookutils.variableLibrary.getLibrary("vl_settings")`), so the definition is identical in every stage. The shared logic of silver, gold and scope also lives in `lib/fabriclab_lib` for unit tests.

## Sources

| Source | Path into Fabric | Code |
|---|---|---|
| CSV landing (synthetic) | Upload to `lh_bronze/Files`, then `nb_01_bronze_ingest` or `cj_landing_copy` | `datagen/generate.py`, `ops/upload_landing.py` |
| ECB FX rates (REST, no auth) | `nb_07_api_fx_rates`, incremental `MERGE` | `ops/api_sources.md` |
| Open-Meteo weather (REST, no auth) | `pl_api_weather` Copy activity per city through connection `conn-open-meteo-anon`, then `nb_07_api_weather_load` | `infra/fabric/connections.tf` |
| Fabric REST API | `nb_08_api_fabric_admin` with the token of the running identity | `ops/api_sources.md` |
| Event stream | `ops/stream_producer.py` to the `es_orders_rt` custom endpoint; Eventstream sample data | `workspace/es_orders_rt.Eventstream` |
| Azure SQL Database | Mirrored database `md_sqldb_fabric_lab` through a workspace-identity connection | `infra/azure/fabric_links.tf`, `infra/azure/sql/` |
| ADLS Gen2 | Shortcut `lh_bronze/Files/external` through a workspace-identity connection | `infra/azure/fabric_links.tf` |
| Auth tables | `data/TR_AUTH_PERMISSIONS*.csv`, `data/user_directory.csv` through the bronze load | [`governance.md`](governance.md) |

## Real-time path

1. `ops/stream_producer.py` sends synthetic orders to the Eventstream custom endpoint. The connection string comes from the environment variable `FABRIC_ES_CONNECTION_STRING`.
2. `es_orders_rt` writes to `eh_telemetry` / `kqldb_telemetry` table `orders_rt`.
3. An update policy fills `orders_rt_clean`. Materialized views `orders_rt_1m` and `orders_rt_latest` aggregate it (`workspace/kql/03_realtime.kql`).
4. `kqldash_ops` shows the stream. `act_orders_spike` (Activator) fires on a per-minute spike; `act_dq_alert` fires on `negative_sales` events from a KQL query.

Diagram: [`docs/diagrams/realtime.svg`](diagrams/realtime.svg) (source `docs/diagrams/specs/realtime.json`).

Live run (dev, 2026-12-12): `ops/stream_producer.py` sent 800 events.

| Table or check | Result |
|---|---|
| `orders_rt` | 800 rows |
| `orders_rt_clean` | 800 rows |
| `orders_rt_1m` | 25 rows |
| Latency (send to row in `orders_rt`) | p50 0.43 s, p95 1.03 s, max 3.1 s |
| `orders_rt_spikes(lookback, factor=3.0)` | flagged only the burst minute, ratio 13 to 33 |

## Applications on the SQL database

- `sqldb_app` is an SDK-style SQL project (`sqldb.sqlproj`) with tables `access_request`, `audit_log` and view `v_approved_usergroups`.
- `udf_access_request` inserts a pending access request through a `SqlDbNative` connection. `udf_scope` returns the caller's scope from `wh_gold`.
- `gql_sales` exposes gold data through API for GraphQL. `da_sales` is a Data agent over `lh_gold` and `sm_sales`.

## Orchestration

| Tool | Item | What it runs |
|---|---|---|
| Data pipeline | `pl_daily` | `bronze_ingest` → `calendar` (Dataflow refresh) → `silver` → `dq_checks` → `gold` → `security_sync` |
| Data pipeline | `pl_api_weather` | ForEach city: Copy activity, then `nb_07_api_weather_load` |
| Apache Airflow job | `af_orchestration` | DAG `dag_pl_daily_then_dbt`: runs `pl_daily` through the Fabric job API, polls it, then runs dbt when the project is in the DAG folder. Published to dev, never run: the DAG needs a connection with a client secret |
| dbt | `dbt/` | Staging, security, intermediate and mart models on `wh_gold` with the `fabric` adapter; workflow `dbt.yml` |
| Spark job definition | `sjd_optimize` | Table maintenance |
| Notebook | `nb_90_tests` | In-Fabric tests, optional end-to-end `runMultiple` |

## Environments and workspaces

One workspace per stage: `ws-fabriclab-dev`, `-test`, `-prod`, plus `-ado` (`infra/fabric/workspaces.tf`, `stages` default `dev`, `test`, `prod`). Microsoft Learn: [workspaces](https://learn.microsoft.com/en-us/fabric/fundamentals/workspaces).

Why one workspace per stage:

| Reason | Effect in this lab |
|---|---|
| Security boundary | Workspace roles and the OneLake roles are per workspace. A tester in `test` has no access to `prod`. See [permission model](https://learn.microsoft.com/en-us/fabric/security/permission-model) |
| Git branch connection | A workspace binds to one branch and one folder. Only `ws-fabriclab-ado` (Azure Repos) is bound now. `ws-fabriclab-dev` (GitHub) is bound when `TF_VAR_github_pat` is set (`infra/release/main.tf`, `infra/devops/fabric_git.tf`). See [Git integration](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/intro-to-git-integration) |
| Item ids | Every item gets a new id per workspace. `deploy/parameter.yml` maps the placeholder ids in the item definitions to the ids of the target workspace |
| Workspace identity | Each workspace has its own system-assigned identity (`infra/fabric/workspaces.tf`), used for ADLS and SQL connections. See [workspace identity](https://learn.microsoft.com/en-us/fabric/security/workspace-identity) |
| Capacity assignment | Each workspace is assigned to a capacity (`capacity_id` in `workspaces.tf`; the lab uses one trial capacity for all). A paid setup can put `prod` on its own capacity |

| Workspace | Purpose | Who writes | Data | Tests |
|---|---|---|---|---|
| `ws-fabriclab-dev` | Development in the Fabric UI | Developers; optional Git sync on a GitHub branch ([`cicd.md`](cicd.md)); dbt target `dev` | Seed with `ops/seed_env.py` | PR checks, unit tests in `pr_<number>` schemas ([`dbt.md`](dbt.md)) |
| `ws-fabriclab-test` (QA) | Release candidate | `fabric-cicd` through OIDC service principal `fabric-lab-cicd-test` from the `main` commit (`.github/workflows/deploy.yml`, environment `test`) | Seed with `ops/seed_env.py` | `integration.yml`: SQL assertions and `nb_90_tests`; `dbt build` on `test` |
| `ws-fabriclab-prod` | Production | Service principal `fabric-lab-cicd-prod`, same commit, after the required-reviewer approval of environment `prod` | Seed with `ops/seed_env.py` (synthetic data only) | `dbt build` on `prod` |
| `ws-fabriclab-ado` | Azure DevOps comparison: Git integration with Azure Repos | Git sync from the branch `fabric-git-sync` (`mirror-ado.yml`, `ops/git_sync_branch.sh`) | Not part of the seed path | None. Only items without stage ids sync (see [`runbook.md`](runbook.md)) |

`ops/seed_env.py <workspace id>` loads `data/` into the lakehouse, runs the Warehouse SQL in `workspace/warehouse` and starts `pl_daily` (`--skip-pipeline` skips it). With `--admins-see-all` (used by the deploy to test and prod) it also adds the human workspace admins to the access tables with the `g-controlling-all` rules. The names come from the workspace roles, so no admin login is in this repo.

### Parameters per stage

[`deploy/parameter.yml`](../deploy/parameter.yml) holds `find_replace` rules. Every rule has the keys `dev`, `test` and `prod`. In the current file the replacement is the same expression for all three: `$items.<Type>.<name>.$id` or `$workspace.$id`, which `fabric-cicd` resolves against the target workspace. So the same item folder produces the right ids in each stage. `tests/deploy/test_parameter.py` fails when a placeholder has no rule for a stage. Stage values that are not ids go into the Variable Library `vl_settings` (value sets `test` and `prod`).

### Deployment pipelines

The deployment pipeline `dp-fabriclab` (Development, Test, Production; `infra/release/main.tf`) exists to compare the Fabric-native promotion with `fabric-cicd`. It is not the promotion path. Microsoft Learn: [deployment pipelines](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/intro-to-deployment-pipelines), [manage deployment](https://learn.microsoft.com/en-us/fabric/cicd/manage-deployment).

## CI/CD band

- Developers work on GitHub. `main` is protected; PR checks run in `pr.yml`.
- `deploy.yml` runs `deploy/deploy.py` (`fabric-cicd`) on a push to `main`: environment `test`, then `prod` behind a required reviewer. `deploy/parameter.yml` replaces placeholder GUIDs with the ids of the target workspace.
- `integration.yml` runs the SQL assertions and `nb_90_tests` against the test workspace after a deploy.
- `mirror-ado.yml` pushes every `main` commit to Azure Repos. Azure Pipelines (`pipelines/*.yml`) run the same CI, PR and deploy stages. Fabric Git integration binds `ws-fabriclab-ado` to that repo.
- The deployment pipeline `dp-fabriclab` (Development, Test, Production) exists as a UI comparison tool. It is not the promotion path.

Details: [`cicd.md`](cicd.md).

## Identities

| Identity | Created in | Used for |
|---|---|---|
| App `fabric-terraform-user` (`api://fabric_terraform_provider`) | `infra/bootstrap/apps.tf` | User-context token for the Fabric Terraform provider (`az login --scope api://fabric_terraform_provider/.default`) |
| Apps and SPs `fabric-lab-cicd-test`, `fabric-lab-cicd-prod` | `infra/bootstrap/stage_apps.tf` | Deploy of one stage. GitHub OIDC only from the environment of the same name, Azure DevOps only through `sc-fabric-lab-<stage>`. Workspace Admin only in `ws-fabriclab-<stage>`. No secret |
| App and SP `fabric-lab-cicd` | `infra/bootstrap/apps.tf` | dbt unit tests on dev (`environment:dev`) and the mirror to Azure Repos (`main`). Workspace Admin in `dev` and `ado`, no role in test or prod. No secret |
| Group `sg-fabric-api-principals` | `infra/bootstrap/groups.tf` | Scope of the tenant setting *Service principals can use Fabric APIs* |
| Workspace identity (system-assigned) | `infra/fabric/workspaces.tf` | ADLS and SQL connections, shortcut and mirroring without keys (`infra/azure`) |
| Groups `g-*` and test users | `infra/bootstrap` | Personas of the auth tables (`g-sales-at`, `g-sales-de`, `g-controlling-all`, `g-dq-stewards`, `g-viewers`) |
| Groups `gov-*` | `infra/governance/entra.tf` | One group per Restriction for OneLake roles and audit |
