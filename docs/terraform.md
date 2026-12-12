# Terraform coverage for Microsoft Fabric

The lab uses these providers:

| Provider | Version | Used in |
|---|---|---|
| `microsoft/fabric` | `~> 1.16`, `preview = true` | `infra/fabric`, `infra/release`, `infra/governance`, `infra/azure`, `infra/devops` |
| `hashicorp/azuread` | `~> 3.10` | `infra/bootstrap`, `infra/governance` |
| `microsoft/azuredevops` | `~> 1.16` | `infra/devops` |
| `hashicorp/azurerm`, `Azure/azapi` | `~> 4.0`, `~> 2.0` | `infra/azure` (budget, policy, SQL server, storage; free SQL database via `azapi`) |

Rule of this repo: **Terraform owns tenant objects and item shells. `fabric-cicd` owns item content.** T-SQL inside the Warehouse is neither; it runs as SQL scripts or dbt.

## Coverage matrix

| Object | Terraform | Resource in this repo | Otherwise |
|---|---|---|---|
| Capacity (F SKU on Azure) | `azurerm` / `azapi`, not the Fabric provider | not used (trial capacity) | Trial capacity: portal only; read with `data.fabric_capacity` |
| Capacity assignment | Yes | `fabric_workspace.capacity_id` (`infra/fabric/workspaces.tf`) | |
| Workspaces, workspace identity | Yes | `fabric_workspace` with `identity = { type = "SystemAssigned" }` | |
| Workspace roles | Yes | `fabric_workspace_role_assignment` (`infra/fabric/roles.tf`, `infra/governance/workspace.tf`) | |
| Domains and domain assignment | Yes | `fabric_domain`, `fabric_domain_workspace_assignments` (`infra/fabric/domain.tf`) | |
| Tags | Yes | `fabric_tag` (`infra/release/main.tf`) | |
| Folders | Yes | `fabric_folder` (`infra/release/main.tf`) | |
| Item shells: lakehouse, warehouse, eventhouse, KQL database, SQL database, environment, variable library | Yes | `fabric_lakehouse`, `fabric_warehouse`, `fabric_eventhouse`, `fabric_kql_database`, `fabric_sql_database`, `fabric_environment`, `fabric_variable_library` (`infra/fabric/items.tf`) | |
| Spark custom pool, environment compute | Yes | `fabric_spark_custom_pool`, `fabric_spark_environment_settings` | |
| Environment libraries (wheel) | No | | Environment definition through `fabric-cicd` or REST; see [`testing.md`](testing.md) |
| Connections | Yes | `fabric_connection` (REST anonymous, ADLS and SQL with workspace identity, GitHub source control), `fabric_connection_role_assignment` | OAuth2 credentials are not supported by the provider |
| Shortcuts | Yes | `fabric_shortcut` (OneLake in `infra/release`, ADLS Gen2 in `infra/azure`) | |
| Mirrored database | Yes | `fabric_mirrored_database` (`infra/azure/fabric_links.tf`) | Start and stop: REST (`infra/azure/scripts/start-mirroring.sh`) |
| Deployment pipelines | Yes | `fabric_deployment_pipeline` (`infra/release/main.tf`) | Deploy runs and rules: UI or REST |
| Git integration | Yes | `fabric_workspace_git` (GitHub in `infra/release`, Azure DevOps in `infra/devops`) | Commit and update: UI or Git REST APIs |
| OneLake security roles (RLS, CLS) | Yes, preview | `fabric_onelake_data_access_security` (`infra/governance/onelake.tf`) | Fallback `infra/governance/apply_roles.py` (REST PUT) |
| Tenant settings | Yes, Fabric admin | `fabric_tenant_setting` (`infra/devops`, cross-geo Git) | |
| Entra apps, groups, users, federated credentials | Yes (`azuread`) | `infra/bootstrap`, `infra/governance/entra.tf` | |
| Azure DevOps project, repo, policies, service connection, environments, variable groups, pipelines | Yes (`azuredevops`) | `infra/devops` | |
| Item definitions at scale (notebooks, pipelines, reports, semantic models, UDF, GraphQL, Eventstream, Dataflow, Copy job) | Possible per item (definition parts), not practical | not used | `fabric-cicd` from `workspace/` with `deploy/parameter.yml` |
| Warehouse DDL, data, RLS, CLS, DDM | No | | T-SQL in `workspace/warehouse`, dbt |
| Semantic model refresh, notebook runs | No (jobs only via `item_job_scheduler`) | | Pipelines, `ops/run_item.py`, REST |
| Item permissions (share, Read, ReadData, ReadAll) | No | | Fabric UI or REST |
| Sensitivity labels | No | | Purview, Fabric UI |
| Activator (Reflex) content | Shell resource exists (`fabric_activator`, not used here) | | UI. This lab's Reflex definitions are rejected by the service, so `fabric-cicd` skips them too |
| Data agent, Airflow job, KQL dashboard | Not used here | | `deploy/deploy.py --environment dev --only-types ...`, dev workspace only |

Source of the resource list: [`docs/limits.md`](limits.md) section 17 (provider docs as of 2026-12-11). Resources not used in this repo are listed from the provider docs, not tested here.

## Stacks and state

| Stack | Reads state of | Notes |
|---|---|---|
| `infra/bootstrap` | `infra/devops` (optional, for the ADO federated credential) | Creates the CI/CD service principal and the Fabric provider app |
| `infra/fabric` | `infra/bootstrap` | Needs `capacity_display_name` |
| `infra/release` | `infra/fabric` | GitHub Git integration only when `github_pat` is set |
| `infra/governance` | `infra/fabric` | Reads the auth CSVs from `data/` |
| `infra/azure` | `infra/fabric` | Skips Fabric resources when the workspace has no identity |
| `infra/devops` | `infra/bootstrap`, `infra/fabric` | Two phases (`repo_seeded`) |

- State is local (`terraform.tfstate`, git-ignored). There is no remote backend; one operator applies.
- Every stack must show `No changes` on a second `plan`.
- CI runs `terraform fmt -check`, `init -backend=false` and `validate` for every stack (`ci.yml`, `pr.yml`); `tests/cicd/test_pr_validation.py` fails when a stack is missing from the matrix.
- `tests/governance` runs `terraform test` with mock providers (plan only).

## Authentication

- All providers use Azure CLI (`use_cli = true`). No secret in variables.
- The Fabric provider needs a user token for a custom app: `infra/bootstrap/apps.tf` creates `fabric-terraform-user` with identifier URI `api://fabric_terraform_provider`, an `access` scope, delegated Power BI scopes and pre-authorised Azure CLI. Sign in with:

  ```sh
  az login --tenant <tenant-id> --allow-no-subscriptions \
    --scope api://fabric_terraform_provider/.default
  ```

- Some Fabric resources do not support service principals. `fabric_workspace_git` with automatic Azure DevOps credentials works only with a user identity, so `infra/devops` is applied by a user.
- Service principals need the tenant setting *Service principals can use Fabric APIs*, scoped to `sg-fabric-api-principals`.
- Use a separate CLI profile for the lab (`export AZURE_CONFIG_DIR=$HOME/.azure-fabric-lab`) so the lab login does not replace your work login.

## When to pick which tool

| Need | Tool |
|---|---|
| Workspaces, roles, groups, connections, pipelines, policies | Terraform |
| Item content from dev to test to prod | `fabric-cicd` |
| Warehouse objects and security | T-SQL scripts, dbt |
| One-off operations (start mirroring, run a notebook, scan) | REST via `az rest` or `ops/*.py` |
| Access rules that change daily | Query-time auth tables ([`governance.md`](governance.md)) |
